"""Intraday seal watcher: poll Sina quotes every 10s, notify & emit risk-gated signal."""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from astock.config import load_strategy
from astock.execution import emit_trade_signal
from astock.feeds.sina import fetch_quotes
from astock.notify import send_notify
from astock.storage import get_tz, resolve_data_root
from astock.strategy.paper import PaperRiskGuard
from scripts.paper_ledger import load_state

TZ = get_tz()


def detect_sealed_codes(
    watch_rows: list[dict],
    quotes: dict[str, dict],
    hhmm: str,
) -> list[dict]:
    hits: list[dict] = []
    for r in watch_rows:
        code = r["code"]
        q = quotes.get(code)
        if not q:
            continue
        lim = float(r.get("limit_pct", 10.0))
        if q.get("pct", 0.0) >= lim - 0.15 and float(q.get("ask1_vol", 1)) == 0.0:
            window = "09:35前正式" if hhmm <= "09:35" else "09:35-10:00影子"
            hits.append({
                "code": code,
                "name": r["name"],
                "seal_time": hhmm,
                "window": window,
                "last": q.get("last"),
                "pct": q.get("pct"),
            })
    return hits


def run_watch(
    root: Path | None = None,
    poll_seconds: int = 10,
    max_loops: int = 180,
    stop_event: threading.Event | None = None,
    ignore_cutoff: bool = False,
) -> list[dict]:
    d_root = resolve_data_root(root)
    daban_f = d_root / "hot/daban926.json"
    if not daban_f.exists():
        return []
    daban = json.loads(daban_f.read_text(encoding="utf-8"))
    rows = daban.get("rows") or []
    if not rows:
        return []

    cfg = load_strategy(d_root / "astock/config/strategy.json")
    seen: set[str] = set()
    triggered_all: list[dict] = []
    log_path = d_root / "records/seal_watch.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    codes = [r["code"] for r in rows]

    for _ in range(max_loops):
        if stop_event is not None and stop_event.is_set():
            break
        dt = datetime.now(TZ)
        hhmm = dt.strftime("%H:%M")
        if not ignore_cutoff and hhmm > "10:00":
            break
        try:
            quotes = fetch_quotes(codes)
        except Exception:
            quotes = {}
        for hit in detect_sealed_codes(rows, quotes, hhmm):
            if hit["code"] in seen:
                continue
            seen.add(hit["code"])
            triggered_all.append(hit)
            with log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": dt.isoformat(), **hit}, ensure_ascii=False) + "\n")

            if hit["window"] == "09:35前正式":
                state = load_state(d_root, cfg)
                risk = PaperRiskGuard(cfg).evaluate(
                    nav=state["nav"],
                    peak_nav=state["peak_nav"],
                    loss_streak=state["loss_streak"],
                    emo_stage=daban.get("mode", "分歧"),
                    open_positions=len(state["positions"]),
                )
                emit_trade_signal(
                    d_root,
                    signal={"action": "BUY", "code": hit["code"], "name": hit["name"], "price": hit["last"], "reason": f"{hit['seal_time']} 首次封板"},
                    risk_can_trade=risk.can_trade,
                    allowed_pos_pct=risk.allowed_pos_pct,
                )
                send_notify(d_root, f"秒板触发 {hit['name']}", f"{hit['seal_time']} 封板 {hit['last']}元 · 风控={risk.level}", slot=f"seal_{hit['code']}")
        if stop_event is not None:
            if stop_event.wait(poll_seconds):
                break
        else:
            time.sleep(poll_seconds)
    return triggered_all


class SealWatchManager:
    def __init__(self, root: Path | None = None) -> None:
        self.root = resolve_data_root(root)
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._started_at: str = ""
        self._last_hits: list[dict] = []

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, ignore_cutoff: bool = False) -> dict[str, Any]:
        with self._lock:
            if self.is_running():
                return self.status()
            self._stop_event.clear()
            self._started_at = datetime.now(TZ).strftime("%H:%M:%S")

            def _worker() -> None:
                hits = run_watch(
                    self.root,
                    poll_seconds=10,
                    max_loops=210,
                    stop_event=self._stop_event,
                    ignore_cutoff=ignore_cutoff,
                )
                self._last_hits = hits

            self._thread = threading.Thread(target=_worker, name="SealWatchThread", daemon=True)
            self._thread.start()
            return self.status()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._stop_event.set()
            return self.status()

    def status(self) -> dict[str, Any]:
        return {
            "running": self.is_running(),
            "started_at": self._started_at,
            "recent_hits": self._last_hits[-5:],
        }


if __name__ == "__main__":
    run_watch(resolve_data_root())
