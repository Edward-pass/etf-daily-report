#!/usr/bin/env python3
"""
ETF 资金流向日报 → WxPusher 微信推送

用法：
    python wxpusher_push.py            # 生成并推送当日日报
    python wxpusher_push.py --dry-run   # 只打印内容，不发送
    python wxpusher_push.py --alert "抓取失败"  # 推送告警消息
"""

import os
import sys
import json
import argparse
import datetime
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "docs", "data", "etf_shares.json")
PUSH_MARKER = os.path.join(os.path.dirname(DATA_FILE), ".last_push")
CONFIG_FILE = os.path.join(ROOT, "config.env")
DASHBOARD = os.environ.get("DASHBOARD_URL", "https://digger-yu.github.io/etf/")
API = "https://wxpusher.zjiecode.com/api/send/message"


def load_config():
    cfg = {}
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip().strip('"').strip("'")
    cfg.setdefault("WXPUSHER_APP_TOKEN", os.environ.get("WXPUSHER_APP_TOKEN", ""))
    cfg.setdefault("WXPUSHER_UID", os.environ.get("WXPUSHER_UID", ""))
    return cfg


def fmt(x, nd=1):
    return f"{x:,.{nd}f}"


def signed(x, nd=1):
    return f"{'+' if x >= 0 else '−'}{fmt(abs(x), nd)}"


def build_report():
    data = json.load(open(DATA_FILE, encoding="utf-8"))
    records = data.get("records", {})
    if not records:
        return None, "ETF 数据文件为空，无法生成日报。"

    dates = sorted(records.keys())
    latest = dates[-1]
    today = records[latest]
    d_latest = datetime.date.fromisoformat(latest)
    # 数据缺口保护：上一个记录超过 7 天，视为不可比，不做环比
    prev = {}
    if len(dates) > 1:
        d_prev = datetime.date.fromisoformat(dates[-2])
        if (d_latest - d_prev).days <= 7:
            prev = records[dates[-2]]

    # 合计
    total_aum = sum(v.get("aum") or 0 for v in today.values())
    total_prev_aum = sum(v.get("aum") or 0 for v in prev.values()) if prev else None
    total_shares = sum(v.get("shares") or 0 for v in today.values())

    # 逐标的资金净流入 = 份额变化 × 当日净值
    flows = []
    for name, v in today.items():
        p = prev.get(name)
        nav = v.get("nav") or 0
        cur_s = v.get("shares")
        if not p or cur_s is None or p.get("shares") is None or not nav:
            continue
        d_shares = cur_s - p["shares"]
        flows.append((name, d_shares * nav, d_shares))
    flows.sort(key=lambda x: x[1], reverse=True)

    net_inflow = sum(f[1] for f in flows)
    inflow = [f for f in flows if f[1] > 0][:3]
    outflow = [f for f in flows if f[1] < 0][-3:][::-1]

    d = datetime.date.fromisoformat(latest)
    lines = []
    lines.append(f"## ETF 资金流向日报 {d.strftime('%m-%d')}")
    lines.append("")
    lines.append(f"**全市场总规模** {fmt(total_aum, 0)} 亿元")
    if prev and total_prev_aum:
        lines.append(f"**当日规模变动** {signed(total_aum - total_prev_aum, 1)} 亿元")
        lines.append(f"**当日资金净流入** {signed(net_inflow, 1)} 亿元")
    lines.append(f"**总份额** {fmt(total_shares, 0)} 亿份")
    lines.append("")
    if inflow:
        lines.append("**净流入 TOP3**")
        for i, (name, amt, _) in enumerate(inflow, 1):
            lines.append(f"{i}. {name} {signed(amt, 2)} 亿")
    if outflow:
        lines.append("")
        lines.append("**净流出 TOP3**")
        for i, (name, amt, _) in enumerate(outflow, 1):
            lines.append(f"{i}. {name} {signed(amt, 2)} 亿")
    if not prev:
        lines.append("")
        lines.append("> 无上一交易日可比数据，仅展示最新存量")
    else:
        # ---------- 国家队持仓变化总结 ----------
        CORE = ["沪深300", "上证50", "中证A500"]          # 汇金主战场
        BROAD = ["中证500", "中证1000", "科创50", "双创50", "创业板指",
                 "科创100", "深证100", "国证2000"]
        ALL_BROAD = CORE + BROAD

        # 连续交易日窗口（最多 21 个），遇超过 7 天的缺口就截断
        contig = [dates[-1]]
        for i in range(len(dates) - 2, -1, -1):
            gap = (datetime.date.fromisoformat(contig[0]) -
                   datetime.date.fromisoformat(dates[i])).days
            if gap > 7:
                break
            contig.insert(0, dates[i])
            if len(contig) >= 21:
                break

        def broad_flow(cur_r, pre_r):
            per, tot = {}, 0.0
            for n in ALL_BROAD:
                a, b = pre_r.get(n), cur_r.get(n)
                if not a or not b:
                    continue
                if a.get("shares") is None or b.get("shares") is None:
                    continue
                nav = b.get("nav") or 0
                if not nav:
                    continue
                val = (b["shares"] - a["shares"]) * nav
                per[n] = val
                tot += val
            return tot, per

        daily = []
        for i in range(1, len(contig)):
            tot, per = broad_flow(records[contig[i]], records[contig[i - 1]])
            daily.append((contig[i], tot, per))

        _, today_total, today_per = daily[-1]
        sign = 1 if today_total > 0 else -1
        streak = 0
        for _, tot, _per in reversed(daily):
            if tot * sign > 0:
                streak += 1
            else:
                break

        sum5 = sum(tot for _, tot, _per in daily[-5:])
        sum_all = sum(tot for _, tot, _per in daily)

        ups = sorted([(n, v) for n, v in today_per.items() if v > 0],
                     key=lambda x: x[1], reverse=True)[:2]
        dns = sorted([(n, v) for n, v in today_per.items() if v < 0],
                     key=lambda x: x[1])[:2]
        core_sum = sum(today_per.get(n, 0) for n in CORE)

        posture = "净买入" if today_total > 0 else "净卖出"
        lines.append("")
        lines.append(f"### 国家队持仓变化总结 {d.strftime('%m-%d')}")
        lines.append(f"- 今日宽基净申购 **{signed(today_total, 1)} 亿元**，方向 **{posture}**")
        lines.append(f"- 汇金主战场（沪深300/上证50/中证A500）合计 {signed(core_sum, 1)} 亿元")
        if ups:
            lines.append("- 加仓：" + "、".join(f"{n} {signed(v, 1)}亿" for n, v in ups))
        if dns:
            lines.append("- 减仓：" + "、".join(f"{n} {signed(v, 1)}亿" for n, v in dns))
        if len(daily) > 5:
            lines.append(f"- 近5日累计 {signed(sum5, 1)} 亿元 ／ "
                         f"近{len(daily)}日累计 {signed(sum_all, 1)} 亿元")
        else:
            lines.append(f"- 近{len(daily)}日累计 {signed(sum_all, 1)} 亿元")
        tail = "（数据窗口内）" if streak >= len(daily) else ""
        lines.append(f"- 连续{posture} {streak} 个交易日{tail}")

        concl = f"今日国家队呈{posture}"
        if ups:
            concl += f"，主要加仓{ups[0][0]}"
        if dns:
            concl += f"，主要减仓{dns[0][0]}"
        concl += "。"
        lines.append("")
        lines.append(f"**结论**：{concl}")
        lines.append("> 口径：宽基 ETF 份额增加≈一级市场申购进场，减少≈赎回离场。"
                     "国家队主要通过宽基 ETF 操作，故以份额变化做代理；"
                     "真实持仓（汇金/证金持股）只有半年报披露")
    lines.append("")
    lines.append(f"[查看完整仪表盘]({DASHBOARD})")
    lines.append("")
    lines.append("> 数据来源：沪深交易所 · 仅供研究参考，不构成投资建议")

    return latest, "\n".join(lines)


def send(content, summary, cfg, dry_run=False):
    token = cfg.get("WXPUSHER_APP_TOKEN", "")
    uid = cfg.get("WXPUSHER_UID", "")
    if dry_run:
        print("=== DRY RUN ===")
        print("summary:", summary)
        print("-" * 40)
        print(content)
        return True
    if not token or not uid:
        print("[error] 未配置 WXPUSHER_APP_TOKEN / WXPUSHER_UID，跳过推送")
        return False

    payload = {
        "appToken": token,
        "content": content,
        "summary": summary[:99],
        "contentType": 3,          # 3 = Markdown
        "uids": [u.strip() for u in uid.split(",") if u.strip()],
    }
    req = urllib.request.Request(
        API,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = json.loads(r.read().decode("utf-8"))
        print(f"[wxpusher] {body}")
        return body.get("code") == 1000 or body.get("success") is True
    except Exception as e:
        print(f"[error] WxPusher 推送异常: {e}")
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--alert", metavar="MSG")
    ap.add_argument("--skip-if-stale", action="store_true",
                    help="最新数据不是今天时跳过推送（GitHub Actions 用，避免节假日重复推）")
    ap.add_argument("--skip-if-pushed", action="store_true",
                    help="同一日期已推送过则跳过（配合多次兜底 cron 用）")
    args = ap.parse_args()
    cfg = load_config()

    if args.alert:
        ok = send(f"## ETF 数据抓取异常\n\n{args.alert}\n\n请登录服务器查看日志。",
                  "ETF 抓取异常", cfg, args.dry_run)
        sys.exit(0 if ok else 1)

    latest, content = build_report()
    if args.skip_if_stale and latest != datetime.date.today().isoformat():
        print(f"[skip] 最新数据为 {latest}，非今日，跳过推送（可能非交易日或数据未更新）")
        sys.exit(0)
    if args.skip_if_pushed and os.path.exists(PUSH_MARKER):
        try:
            pushed = open(PUSH_MARKER, encoding="utf-8").read().strip()
        except OSError:
            pushed = ""
        if pushed == latest:
            print(f"[skip] {latest} 已推送过，跳过重复推送")
            sys.exit(0)

    if not content:
        latest, content = "-", "## ETF 日报\n\nETF 数据为空，今日无可用数据。"

    ok = send(content, f"ETF日报 {latest}", cfg, args.dry_run)
    if ok and not args.dry_run and args.skip_if_pushed:
        try:
            os.makedirs(os.path.dirname(PUSH_MARKER), exist_ok=True)
            with open(PUSH_MARKER, "w", encoding="utf-8") as f:
                f.write(latest)
        except OSError as e:
            print(f"[warn] 写入推送标记失败: {e}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
