# ETF 资金流向日报（GitHub Actions 版）

每个交易日北京时间 **18:00** 自动抓取沪深交易所 ETF 份额 +
东方财富净值，算出资金流向和「国家队持仓变化总结」，通过 **WxPusher**
推送到微信，同时把数据提交回仓库、自动更新仪表盘 Pages。

## 目录结构

```
.
├── .github/workflows/
│   ├── etf-daily.yml      # 每日 18:00 抓数据 + 推送（北京时间）
│   └── pages.yml          # 每次 push 自动部署仪表盘到 GitHub Pages
├── scripts/
│   ├── fetch_data.py      # 抓取与汇总（已适配新版 akshare）
│   ├── nav_source.py      # 轻量净值源（东财 f10/lsjz，单请求）
│   ├── wxpusher_push.py   # 日报生成 + WxPusher 推送
│   └── requirements.txt
└── docs/
    ├── index.html         # ECharts 仪表盘
    └── data/etf_shares.json
```

## 部署步骤

### 1. 建仓库并上传

在 GitHub 新建一个仓库（Public / Private 都行），把本目录全部内容传上去
（网页上传 / GitHub Desktop / `git push` 均可）。**注意保留 `.github`
这个隐藏目录**，网页拖拽上传有时会漏掉它。

### 2. 配置两个 Secret

仓库 → **Settings → Secrets and variables → Actions → New repository secret**

| Name | Value |
|---|---|
| `WXPUSHER_APP_TOKEN` | 你的 WxPusher appToken（`AT_` 开头） |
| `WXPUSHER_UID` | 你的 UID（`UID_` 开头） |

### 3. 开启 Actions 写权限

**Settings → Actions → General → Workflow permissions** 选
**Read and write permissions**，否则最后一步提交数据会失败（403）。

### 4. 开启仪表盘 Pages（可选）

**Settings → Pages → Source** 选 **GitHub Actions**。
开启后访问 `https://<你的用户名>.github.io/<仓库名>/`，
日报里的链接会自动指向这个地址。

### 5. 手动跑一次验证

**Actions → ETF 日报推送 → Run workflow**（date 留空）。
看日志里是否有 `[wxpusher] {'code': 1000 ...}`，微信应收到一条日报。

## 定时说明

- cron 写的是 `0 10 * * 1-5`，即 **UTC 10:00 = 北京时间 18:00**，周一至周五。
- GitHub 的 schedule 有排队延迟，实际常在 18:00–18:30 之间触发，属正常。
- 非交易日（周末/节假日）抓不到当天数据，脚本带 `--skip-if-stale`，
  会跳过推送而不是重发昨天的报告。
- 官方规则：仓库连续 **60 天没有提交**，定时任务会被自动停用；
  这个 workflow 每个交易日都会提交数据，正常使用不会触发。
- 补跑某一天：手动触发时在 `date` 里填 `YYYYMMDD`。

## 本地验证（可选）

```bash
pip install -r scripts/requirements.txt
python scripts/fetch_data.py            # 抓今天
python scripts/wxpusher_push.py --dry-run   # 只看内容不发
```

## 口径

宽基 ETF 份额增加≈一级市场申购进场，减少≈赎回离场。国家队主要通过宽基
ETF 操作，因此用份额变化做观察代理；真实持仓（汇金/证金持股）只有基金
半年报披露。

数据仅供研究参考，不构成投资建议。
