"""Sina real-time & auction snapshot feed (hq.sinajs.cn)."""
from __future__ import annotations

from typing import Any

from .http_client import fetch_text

SINA_HEADERS = {"Referer": "https://finance.sina.com.cn"}


def _sina_sym(code: str) -> str:
    c = str(code).strip()
    if c.startswith(("sh", "sz", "bj")):
        return c
    return f"sh{c}" if c.startswith(("6", "9")) else f"sz{c}"


def parse_sina_quotes(raw_text: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for line in raw_text.splitlines():
        if '="' not in line:
            continue
        left, right = line.split('="', 1)
        sym = left.split("_")[-1]
        code = sym[2:] if len(sym) > 6 else sym
        fields = right.rstrip('";').split(",")
        if len(fields) < 22:
            continue
        prev_close = float(fields[2] or 0)
        open_px = float(fields[1] or 0)
        last_px = float(fields[3] or 0)
        ask1_vol = float(fields[20] or 0)
        bid1_px = float(fields[11] or 0)
        gap = round((open_px - prev_close) / prev_close * 100, 2) if prev_close > 0 and open_px > 0 else 0.0
        pct = round((last_px - prev_close) / prev_close * 100, 2) if prev_close > 0 and last_px > 0 else gap
        out[code] = {
            "code": code,
            "name": fields[0],
            "prev_close": prev_close,
            "open": open_px,
            "last": last_px,
            "gap": gap,
            "pct": pct,
            "ask1_vol": ask1_vol,
            "bid1_px": bid1_px,
            "amount_yi": round(float(fields[9] or 0) / 1e8, 3),
        }
    return out


def fetch_quotes(codes: list[str], batch_size: int = 80) -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for i in range(0, len(codes), batch_size):
        chunk = [_sina_sym(c) for c in codes[i : i + batch_size]]
        if not chunk:
            continue
        url = f"https://hq.sinajs.cn/list={','.join(chunk)}"
        text = fetch_text(url, headers=SINA_HEADERS, encoding="gbk", min_interval_s=0.4, rate_key="sina")
        merged.update(parse_sina_quotes(text))
    return merged
