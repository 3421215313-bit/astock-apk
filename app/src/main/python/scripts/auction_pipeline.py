"""9:26 live auction pipeline: Eastmoney prev ZT + Sina quotes + local chip/emo history + notify."""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from astock.checks import last_trading_day
from astock.config import load_strategy
from astock.feeds.eastmoney import fetch_board_flow, fetch_zb_count, fetch_zt_pool
from astock.feeds.local_history import compute_kline_chip_features, load_chip_meta, load_emo_history_zt
from astock.feeds.sina import fetch_quotes
from astock.notify import send_notify
from astock.storage import get_tz, resolve_data_root
from astock.strategy.auction import build_auction_plan
from astock.strategy.daban import evaluate_daban_candidates
from astock.strategy.emo import classify_emo_v3
from scripts.picks_track import record_picks
from scripts.veto_track import record_vetoes

TZ = get_tz()


def run_auction(root: Path | None = None, base_day: str | None = None, live: bool = True, notify: bool = True) -> dict:
    d_root = resolve_data_root(root)
    cfg = load_strategy(d_root / "astock/config/strategy.json")
    dt = datetime.now(TZ)
    today = dt.strftime("%Y-%m-%d")
    prev_day = base_day or last_trading_day(dt)
    prev_ymd = prev_day.replace("-", "")

    hot = d_root / "hot"
    rec = d_root / "records"
    hot.mkdir(parents=True, exist_ok=True)
    rec.mkdir(parents=True, exist_ok=True)

    if live:
        zt_pool = fetch_zt_pool(prev_ymd)
        zb_cnt = fetch_zb_count(prev_ymd)
        boards = fetch_board_flow()
        quotes = fetch_quotes([r["code"] for r in zt_pool])
    else:
        zt_pool, zb_cnt, boards, quotes = [], 0, {}, {}

    chip_meta = load_chip_meta(d_root)
    emo_hist_20d = load_emo_history_zt(d_root, limit=20)

    candidates = []
    board_yz_map: dict[str, int] = {}
    for r in zt_pool:
        code = r["code"]
        q = quotes.get(code, {})
        gap = float(q.get("gap", 0.0))
        lim = float(r.get("limit_pct", 10.0))
        b = r.get("board", "")
        if gap >= lim - 0.5:
            board_yz_map[b] = board_yz_map.get(b, 0) + 1
        kline_feat = compute_kline_chip_features(d_root, code)
        meta = chip_meta.get(code, {})
        candidates.append({
            **r,
            **kline_feat,
            **meta,
            "gap": gap,
            "open_type": "一字" if gap >= lim - 0.5 else "换手",
        })
    for c in candidates:
        c["board_yz"] = board_yz_map.get(c.get("board", ""), 0)

    zt_cnt = len(zt_pool)
    max_board = max((int(r.get("lb", 1)) for r in zt_pool), default=1)
    seal_rate = round(zt_cnt / max(1, zt_cnt + zb_cnt) * 100, 1) if zt_cnt else 100.0
    emo_stage = classify_emo_v3(zt_cnt, 0, max_board, history_zt_20d=emo_hist_20d, cfg=cfg)
    emo_ctx = {
        "stage": emo_stage,
        "zt_count": zt_cnt,
        "prev_zt_count": zt_cnt,
        "max_board": max_board,
        "prev_seal_rate": seal_rate,
        "prev_fried_count": zb_cnt,
    }

    daban_res = evaluate_daban_candidates(candidates, emo_ctx, boards, cfg)
    dir_boards = [k for k, v in sorted(boards.items(), key=lambda kv: -kv[1].get("em", 0))[:2]]
    auction_res = build_auction_plan(candidates, emo_stage, dir_boards, {}, cfg)

    daban_out = {"date": today, "base_day": prev_day, "updated_at": dt.strftime("%H:%M:%S"), **daban_res}
    plan_out = {"date": today, "base_day": prev_day, "updated_at": dt.strftime("%H:%M:%S"), **auction_res}
    (hot / "daban926.json").write_text(json.dumps(daban_out, ensure_ascii=False, indent=2), encoding="utf-8")
    (hot / "plan926.json").write_text(json.dumps(plan_out, ensure_ascii=False, indent=2), encoding="utf-8")

    record_picks(rec / "picks_track.csv", today, auction_res["picks"])
    record_vetoes(rec / "veto_track.csv", today, auction_res["vetoed"])

    if notify:
        top_names = "、".join(f"{r['name']}({r['gap']:+}%)" for r in daban_res["rows"][:3]) or "无（今日空仓）"
        send_notify(d_root, f"9:26 打板名单 · {daban_res['mode']}档", f"可打 {len(daban_res['rows'])} 只：{top_names}", slot="092610")

    return {"daban": daban_out, "plan": plan_out, "emo": emo_ctx}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=None)
    parser.add_argument("--base-day", default=None)
    args = parser.parse_args()
    res = run_auction(resolve_data_root(args.root), base_day=args.base_day, live=True)
    print(f"9:26 冻结完成：可打 {len(res['daban']['rows'])} 只，一字核心 {len(res['daban']['core_watch'])} 只")


if __name__ == "__main__":
    main()
