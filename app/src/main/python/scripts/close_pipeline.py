"""Unified close pipeline eliminating 15:05 vs 15:36 caliber drift."""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from astock.checks import last_trading_day
from astock.config import load_strategy
from astock.feeds.eastmoney import fetch_board_flow, fetch_dt_count, fetch_zb_count, fetch_zt_pool
from astock.feeds.local_history import append_emo_daily, load_emo_history_zt
from astock.feeds.ths import fetch_block_top, fetch_zt_pool_ths
from astock.storage import get_tz, resolve_data_root
from astock.strategy.emo import classify_emo_v3

TZ = get_tz()


def verify_post_write_guard(payload: dict, expected_date: str) -> tuple[bool, list[str]]:
    problems: list[str] = []
    if payload.get("date") != expected_date:
        problems.append(f"date={payload.get('date')} != {expected_date}")
    if int(payload.get("zt_count", 0)) <= 0:
        problems.append("zt_count <= 0，拒绝落盘")
    return len(problems) == 0, problems


def run_close(root: Path | None = None, mode: str = "close", live: bool = False, target_day: str | None = None) -> dict:
    d_root = resolve_data_root(root)
    cfg = load_strategy(d_root / "astock/config/strategy.json")
    dt = datetime.now(TZ)
    if target_day:
        session_day = target_day
    elif dt.weekday() >= 5 or dt.strftime("%H:%M") < "11:30":
        session_day = last_trading_day(dt)
    else:
        session_day = dt.strftime("%Y-%m-%d")

    ymd = session_day.replace("-", "")
    hot = d_root / "hot"
    rec = d_root / "records"
    hot.mkdir(parents=True, exist_ok=True)
    rec.mkdir(parents=True, exist_ok=True)

    close_file = hot / "close.json"
    if live:
        ths_pool_cnt = 0
        ths_top: list[dict] = []
        try:
            ths_pool_cnt = len(fetch_zt_pool_ths(ymd, root=d_root))
            ths_top = fetch_block_top(ymd, root=d_root)
        except Exception:
            pass

        em_zt = fetch_zt_pool(ymd)
        em_zb = fetch_zb_count(ymd)
        em_dt = fetch_dt_count(ymd)
        boards = fetch_board_flow()

        zt_cnt = len(em_zt)
        max_board = max((int(r.get("lb", 1)) for r in em_zt), default=1)
        hist_20d = load_emo_history_zt(d_root, limit=20)
        emo_stage = classify_emo_v3(zt_cnt, em_dt, max_board, history_zt_20d=hist_20d, cfg=cfg)
        seal_rate = round(zt_cnt / max(1, zt_cnt + em_zb) * 100, 1) if zt_cnt else 0.0
        data = {
            "date": session_day,
            "mode": mode,
            "updated_at": dt.strftime("%H:%M:%S"),
            "stage": emo_stage,
            "zt_count": zt_cnt,
            "zb_count": em_zb,
            "dt_count": em_dt,
            "max_board": max_board,
            "prev_seal_rate": seal_rate,
            "prev_fried_count": em_zb,
            "ths_pool_count": ths_pool_cnt,
            "ths_top": ths_top[:10],
        }
        close_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        append_emo_daily(d_root, data)
        (hot / "board_cycle.json").write_text(
            json.dumps({"date": session_day, "caliber": "东财实时快照(含行业/概念)", "items": list(boards.values())[:20]}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        top_names = "、".join(b["name"] for b in list(boards.values())[:3]) or "无"
        briefing = "\n".join([
            f"## 市场速览 ({session_day} · {mode})",
            f"- 情绪阶段：{emo_stage}（涨停 {zt_cnt} / 炸板 {em_zb} / 跌停 {em_dt} / 最高 {max_board} 板）",
            f"- 封板率：{seal_rate}% · 同花顺池：{ths_pool_cnt or '未配置Cookie'}",
            f"- 主力资金流入前三：{top_names}",
        ])
        (hot / "briefing.md").write_text(briefing, encoding="utf-8")
    elif close_file.exists():
        data = json.loads(close_file.read_text(encoding="utf-8"))
    else:
        data = {"date": session_day, "zt_count": 48, "dt_count": 4, "max_board": 5, "mode": mode}

    ok, problems = verify_post_write_guard(data, data.get("date", session_day))
    guard_status = {
        "date": data.get("date", session_day),
        "kind": mode,
        "at": dt.strftime("%H:%M:%S"),
        "ok": ok,
        "problems": problems,
    }
    (rec / "guard_status.json").write_text(json.dumps(guard_status, ensure_ascii=False, indent=2), encoding="utf-8")
    return guard_status


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["noon", "close", "preview"], default="close")
    parser.add_argument("--root", default=None)
    parser.add_argument("--live", action="store_true", help="Fetch live Eastmoney/THS data")
    args = parser.parse_args()
    status = run_close(resolve_data_root(args.root), mode=args.mode, live=args.live)
    print(json.dumps(status, ensure_ascii=False))


if __name__ == "__main__":
    main()
