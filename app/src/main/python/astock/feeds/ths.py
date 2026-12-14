"""THS (10jqka) feeds: block_top and paginated limit_up_pool with Cookie/hexin-v auth."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .http_client import fetch_json


def _ths_headers(root: Path | None = None) -> dict[str, str]:
    headers = {"Referer": "https://data.10jqka.com.cn/"}
    cookie = os.environ.get("THS_COOKIE", "").strip()
    hexin_v = os.environ.get("THS_HEXIN_V", "").strip()
    if root and (not cookie or not hexin_v):
        f = root / "astock/config/feeds.json"
        if f.exists():
            try:
                cfg = json.loads(f.read_text(encoding="utf-8"))
                cookie = cookie or cfg.get("ths_cookie", "").strip()
                hexin_v = hexin_v or cfg.get("ths_hexin_v", "").strip()
            except Exception:
                pass
    if cookie:
        headers["Cookie"] = cookie
    if hexin_v:
        headers["hexin-v"] = hexin_v
    return headers


def parse_block_top(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = payload.get("data") or []
    rows: list[dict[str, Any]] = []
    for r in data:
        rows.append({
            "name": str(r.get("name", "")),
            "zt": int(r.get("limit_up_num", 0) or 0),
            "lb_num": int(r.get("continuous_plate_num", 0) or 0),
            "rise": round(float(r.get("change", 0) or 0), 2),
        })
    return rows


def fetch_block_top(date_ymd: str, root: Path | None = None) -> list[dict[str, Any]]:
    url = f"https://data.10jqka.com.cn/dataapi/limit_up/block_top?date={date_ymd}"
    payload = fetch_json(url, headers=_ths_headers(root), min_interval_s=0.8, rate_key="ths")
    return parse_block_top(payload)


def fetch_zt_pool_ths(date_ymd: str, root: Path | None = None) -> list[dict[str, Any]]:
    """分页拉取同花顺涨停池，避免单页 200 行截断；带空响应保护。"""
    all_rows: list[dict[str, Any]] = []
    hdrs = _ths_headers(root)
    page = 1
    while page <= 5:
        url = f"https://data.10jqka.com.cn/dataapi/limit_up/limit_up_pool?page={page}&limit=200&date={date_ymd}"
        payload = fetch_json(url, headers=hdrs, min_interval_s=0.8, rate_key="ths")
        info = ((payload.get("data") or {}).get("info")) or []
        if not info:
            break
        all_rows.extend(info)
        if len(info) < 200:
            break
        page += 1
    return all_rows
