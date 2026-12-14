"""Persistent paper-trading ledger integrated with PaperRiskGuard."""
from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from astock.config import load_strategy
from astock.storage import get_tz, resolve_data_root
from astock.strategy.paper import PaperRiskGuard

TZ = get_tz()


def calc_fee(amount: float, is_sell: bool, cfg: dict[str, Any]) -> float:
    f = cfg.get("paper", {}).get("fees", {})
    comm = max(float(f.get("min_commission", 5.0)), amount * float(f.get("commission_rate", 0.00025)))
    stamp = amount * float(f.get("stamp_duty_sell", 0.0005)) if is_sell else 0.0
    xfer = amount * float(f.get("transfer_rate", 0.00001))
    return round(comm + stamp + xfer, 2)


def load_state(root: Path | None, cfg: dict[str, Any]) -> dict[str, Any]:
    d_root = resolve_data_root(root)
    p = d_root / "records/paper_state.json"
    cap = float(cfg.get("paper", {}).get("capital", 20000))
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"cash": cap, "peak_nav": cap, "nav": cap, "loss_streak": 0, "positions": []}


def save_state(root: Path | None, state: dict[str, Any]) -> None:
    d_root = resolve_data_root(root)
    p = d_root / "records/paper_state.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def paper_buy(root: Path | None, code: str, name: str, price: float, emo_stage: str) -> dict[str, Any]:
    d_root = resolve_data_root(root)
    cfg = load_strategy(d_root / "astock/config/strategy.json")
    state = load_state(d_root, cfg)
    guard = PaperRiskGuard(cfg)
    risk = guard.evaluate(
        nav=state["nav"],
        peak_nav=state["peak_nav"],
        loss_streak=state["loss_streak"],
        emo_stage=emo_stage,
        open_positions=len(state["positions"]),
        holding_days=0,
    )
    if not risk.can_trade:
        return {"ok": False, "reason": "; ".join(risk.reasons)}

    budget = min(state["cash"], state["nav"] * risk.allowed_pos_pct)
    max_budget = state["nav"] * float(cfg["paper"].get("max_pos_pct", 0.30))
    shares = int(budget // (price * 100)) * 100
    if shares < 100 and price * 100 <= min(state["cash"], max_budget):
        shares = 100
    if shares < 100:
        return {"ok": False, "reason": "超预算零成交"}

    amt = shares * price
    fee = calc_fee(amt, is_sell=False, cfg=cfg)
    state["cash"] = round(state["cash"] - amt - fee, 2)
    today = datetime.now(TZ).strftime("%Y-%m-%d")
    pos = {"code": code, "name": name, "shares": shares, "entry_price": price, "entry_date": today, "holding_days": 0}
    state["positions"].append(pos)
    save_state(d_root, state)

    with (d_root / "records/paper_orders.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": datetime.now(TZ).isoformat(), "side": "BUY", **pos, "fee": fee}, ensure_ascii=False) + "\n")
    return {"ok": True, "order": pos, "fee": fee, "state": state}


def paper_eod(root: Path | None, close_prices: dict[str, float]) -> dict[str, Any]:
    d_root = resolve_data_root(root)
    cfg = load_strategy(d_root / "astock/config/strategy.json")
    state = load_state(d_root, cfg)
    guard = PaperRiskGuard(cfg)
    today = datetime.now(TZ).strftime("%Y-%m-%d")
    remaining = []

    for pos in state["positions"]:
        pos["holding_days"] = int(pos.get("holding_days", 0)) + 1
        px = float(close_prices.get(pos["code"], pos["entry_price"]))
        should, reason, exit_px = guard.should_exit(pos["entry_price"], px, px, is_close_time=True)
        if should:
            amt = pos["shares"] * exit_px
            fee = calc_fee(amt, is_sell=True, cfg=cfg)
            pnl = round(amt - fee - pos["shares"] * pos["entry_price"], 2)
            state["cash"] = round(state["cash"] + amt - fee, 2)
            state["loss_streak"] = (state["loss_streak"] + 1) if pnl < 0 else 0
            with (d_root / "records/paper_orders.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": datetime.now(TZ).isoformat(), "side": "SELL", "code": pos["code"], "shares": pos["shares"], "price": exit_px, "pnl": pnl, "reason": reason}, ensure_ascii=False) + "\n")
        else:
            remaining.append(pos)

    state["positions"] = remaining
    mkt_val = sum(p["shares"] * float(close_prices.get(p["code"], p["entry_price"])) for p in remaining)
    state["nav"] = round(state["cash"] + mkt_val, 2)
    state["peak_nav"] = max(state["peak_nav"], state["nav"])
    save_state(d_root, state)

    nav_csv = d_root / "records/paper_nav.csv"
    exists = nav_csv.exists()
    with nav_csv.open("a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "nav", "cash", "loss_streak"])
        if not exists:
            w.writeheader()
        w.writerow({"date": today, "nav": state["nav"], "cash": state["cash"], "loss_streak": state["loss_streak"]})
    return state
