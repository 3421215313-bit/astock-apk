"""Eastmoney feeds: ZT/ZB/DT pools and 15m board capital flow snapshots."""
from __future__ import annotations

from typing import Any

from .http_client import fetch_json

EM_HEADERS = {"Referer": "https://quote.eastmoney.com/"}


def _fmt_hhmm(raw: Any) -> str:
    s = str(raw or "").zfill(6)
    return f"{s[:2]}:{s[2:4]}" if len(s) >= 4 else "15:00"


def parse_zt_pool(payload: dict[str, Any]) -> list[dict[str, Any]]:
    pool = (payload.get("data") or {}).get("pool") or []
    rows: list[dict[str, Any]] = []
    for r in pool:
        code = str(r.get("c", ""))
        lim = 20.0 if code.startswith(("30", "68")) else 10.0
        rows.append({
            "code": code,
            "name": str(r.get("n", "")),
            "lb": int(r.get("lbc", 1) or 1),
            "open_count": int(r.get("zbc", 0) or 0),
            "prev_seal_time": _fmt_hhmm(r.get("fbt")),
            "seal_amt_yi": round(float(r.get("fund", 0) or 0) / 1e8, 2),
            "board": str(r.get("hybk", "")),
            "close": round(float(r.get("p", 0) or 0) / 1000.0, 2),
            "limit_pct": lim,
        })
    return rows


def parse_zb_count(payload: dict[str, Any]) -> int:
    pool = (payload.get("data") or {}).get("pool") or []
    return len(pool)


def parse_dt_count(payload: dict[str, Any]) -> int:
    pool = (payload.get("data") or {}).get("pool") or []
    return len(pool)


def parse_board_flow(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    diff = (payload.get("data") or {}).get("diff") or []
    out: dict[str, dict[str, Any]] = {}
    for r in diff:
        name = str(r.get("f14", "")).strip()
        if not name:
            continue
        em_yi = round(float(r.get("f62", 0) or 0) / 1e8, 2)
        out[name] = {
            "name": name,
            "em": em_yi,
            "pct": round(float(r.get("f3", 0) or 0), 2),
            "stage": "发酵" if em_yi > 10 else ("启动" if em_yi > 0 else "分歧"),
            "up_streak": 2 if em_yi > 5 else (1 if em_yi > 0 else 0),
        }
    return out


def fetch_zt_pool(date_ymd: str) -> list[dict[str, Any]]:
    url = f"https://push2ex.eastmoney.com/getTopicZTPool?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt&Pageindex=0&pagesize=300&sort=fbt%3Aasc&date={date_ymd}"
    return parse_zt_pool(fetch_json(url, headers=EM_HEADERS, min_interval_s=3.0, rate_key="em"))


def fetch_zb_count(date_ymd: str) -> int:
    url = f"https://push2ex.eastmoney.com/getTopicZBPool?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt&Pageindex=0&pagesize=300&sort=zbc%3Adesc&date={date_ymd}"
    return parse_zb_count(fetch_json(url, headers=EM_HEADERS, min_interval_s=3.0, rate_key="em"))


def fetch_dt_count(date_ymd: str) -> int:
    url = f"https://push2ex.eastmoney.com/getTopicDTPool?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt&Pageindex=0&pagesize=300&sort=fund%3Aasc&date={date_ymd}"
    return parse_dt_count(fetch_json(url, headers=EM_HEADERS, min_interval_s=3.0, rate_key="em"))


def fetch_board_flow() -> dict[str, dict[str, Any]]:
    """按行业(t:2)与概念(t:3)分别取最新一笔，避免分页丢失行业板块。"""
    merged: dict[str, dict[str, Any]] = {}
    for fs in ("m:90+t:2", "m:90+t:3"):
        url = (
            "https://push2.eastmoney.com/api/qt/clist/get"
            f"?pn=1&pz=100&po=1&np=1&fltt=2&invt=2&fid=f62&fs={fs}&fields=f12,f14,f3,f62"
        )
        merged.update(parse_board_flow(fetch_json(url, headers=EM_HEADERS, min_interval_s=3.0, rate_key="em")))
    return merged
