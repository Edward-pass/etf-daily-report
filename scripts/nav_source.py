#!/usr/bin/env python3
"""
轻量净值数据源：直接调用东方财富 f10/lsjz 接口（单次请求、按代码缓存）。

替代 akshare.fund_etf_fund_info_em / fund_exchange_nav_hist_em —— 后者会翻页
拉取全部历史（每只基金数十次请求），在服务器上极易超时或被限流。
"""

import time
import datetime
import functools

import requests

API = "https://api.fund.eastmoney.com/f10/lsjz"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://fundf10.eastmoney.com/",
}


@functools.lru_cache(maxsize=256)
def _fetch(code: str, start: str, end: str) -> dict:
    """拉取 [start, end] 区间的净值（YYYY-MM-DD），返回 {date: nav}。最多 3 页。"""
    out = {}
    page = 1
    while page <= 3:
        params = {
            "fundCode": code,
            "pageIndex": str(page),
            "pageSize": "20",
            "startDate": start,
            "endDate": end,
            "_": str(int(time.time() * 1000)),
        }
        r = requests.get(API, params=params, headers={**HEADERS,
                         "Referer": f"https://fundf10.eastmoney.com/jjjz_{code}.html"},
                         timeout=20)
        r.raise_for_status()
        data = r.json().get("Data") or {}
        rows = data.get("LSJZList") or []
        if not rows:
            break
        for row in rows:
            d, v = row.get("FSRQ"), row.get("DWJZ")
            if d and v:
                try:
                    out[d] = float(v)
                except (TypeError, ValueError):
                    pass
        total = data.get("TotalCount") or 0
        if page * 20 >= total:
            break
        page += 1
    return out


def get_nav(code: str, date_str: str | None = None, lookback_days: int = 60):
    """取指定日期净值；date_str=None 时取最新。失败返回 None。"""
    today = datetime.date.today()
    start = (today - datetime.timedelta(days=lookback_days)).isoformat()
    end = today.isoformat()
    try:
        m = _fetch(str(code), start, end)
    except Exception as e:
        print(f"[warn] 净值获取失败 {code}: {e}")
        return None
    if not m:
        return None
    if date_str is None:
        return m[max(m)]
    return m.get(date_str)


def get_nav_history(code: str, date_keys: list | None = None, lookback_days: int = 500):
    """取历史净值 {date: nav}；date_keys 非空时只保留这些日期。"""
    today = datetime.date.today()
    start = (today - datetime.timedelta(days=lookback_days)).isoformat()
    try:
        m = _fetch(str(code), start, today.isoformat())
    except Exception as e:
        print(f"[warn] 历史净值获取失败 {code}: {e}")
        return {}
    if date_keys:
        return {k: v for k, v in m.items() if k in date_keys}
    return m
