"""Standalone A-share dashboard & mobile REST API server (127.0.0.1:8899)."""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from astock.checks import last_trading_day
from astock.config import load_strategy
from astock.feeds.sina import fetch_quotes
from astock.storage import bootstrap_data_dir, bundle_root, get_tz, resolve_data_root
from astock.strategy.auction import build_auction_plan
from astock.strategy.daban import evaluate_daban_candidates
from astock.strategy.emo import classify_emo_v3
from astock.strategy.paper import PaperRiskGuard
from scheduler import AStockScheduler
from scripts.check_feeds import run_feed_checks
from scripts.daban_seal_watch import SealWatchManager
from scripts.paper_ledger import load_state, paper_buy, paper_eod, save_state

TZ = get_tz()


def last_session(now: datetime | None = None) -> str:
    dt = now or datetime.now(TZ)
    if dt.weekday() < 5 and dt.strftime("%H:%M") >= "15:05":
        return dt.strftime("%Y-%m-%d")
    return last_trading_day(dt)


def _read_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def assemble_live_payload(root: Path | None = None) -> dict | None:
    d_root = resolve_data_root(root)
    hot = d_root / "hot"
    rec = d_root / "records"
    daban = _read_json(hot / "daban926.json")
    plan = _read_json(hot / "plan926.json")
    close = _read_json(hot / "close.json")
    if not any((daban, plan, close)):
        return None

    cfg = load_strategy(d_root / "astock/config/strategy.json")
    today = datetime.now(TZ).strftime("%Y-%m-%d")
    emo_stage = (close or {}).get("stage") or "分歧"
    state = load_state(d_root, cfg)
    holding_days = max((int(p.get("holding_days", 0)) for p in state.get("positions", [])), default=0)
    risk = PaperRiskGuard(cfg).evaluate(
        nav=state["nav"],
        peak_nav=state["peak_nav"],
        loss_streak=state["loss_streak"],
        emo_stage=emo_stage,
        open_positions=len(state.get("positions", [])),
        holding_days=holding_days,
    )

    return {
        "mode": "live",
        "date": (close or daban or plan or {}).get("date", today),
        "lastSession": last_session(),
        "_age": 0,
        "_fail": 0,
        "guard": _read_json(rec / "guard_status.json") or {"ok": True, "date": today, "kind": "live", "problems": []},
        "emo": close or {"stage": emo_stage, "zt_count": 0, "dt_count": 0, "max_board": 0},
        "risk": {
            "can_trade": risk.can_trade,
            "level": risk.level,
            "allowed_pos_pct": round(risk.allowed_pos_pct * 100, 1),
            "drawdown_pct": risk.drawdown_pct,
            "loss_streak": risk.loss_streak,
            "holding_days_warn": risk.holding_days_warn,
            "reasons": risk.reasons,
            "capital": cfg["paper"]["capital"],
        },
        "paperState": state,
        "daban": daban or {},
        "plan": plan or {},
        "boardCycle": _read_json(hot / "board_cycle.json") or {"items": []},
        "fundCycle": _read_json(hot / "fund_cycle.json") or {},
        "briefing": (hot / "briefing.md").read_text(encoding="utf-8") if (hot / "briefing.md").exists() else "",
    }


def build_demo_payload(root: Path | None = None) -> dict:
    d_root = resolve_data_root(root)
    cfg = load_strategy(d_root / "astock/config/strategy.json")
    today = datetime.now(TZ).strftime("%Y-%m-%d")
    t_minus_1 = last_session()

    emo_stage = classify_emo_v3(zt_count=68, dt_count=4, max_board=5, history_zt_20d=[42, 55, 61, 48, 70], cfg=cfg)
    emo_ctx = {
        "stage": emo_stage,
        "zt_count": 68,
        "prev_zt_count": 62,
        "dt_count": 4,
        "max_board": 5,
        "prev_seal_rate": 72.5,
        "prev_fried_count": 18,
    }
    board_cycles = {
        "商业航天": {"stage": "发酵", "em": 18.4, "up_streak": 3, "zt": 9},
        "AI算力": {"stage": "启动", "em": 12.1, "up_streak": 2, "zt": 6},
        "食品消费": {"stage": "高潮", "em": -6.5, "up_streak": 0, "zt": 4},
    }
    candidates = [
        {"code": "600118", "name": "中国卫星", "lb": 2, "gap": 3.8, "board": "商业航天", "board_yz": 1, "board_rank": 1, "open_count": 0, "prev_seal_time": "09:34", "is_sec_seal": True, "seal_amt_yi": 1.2, "vol_ratio": 1.3},
        {"code": "002465", "name": "海格通信", "lb": 1, "gap": 2.4, "board": "商业航天", "board_yz": 1, "board_rank": 2, "open_count": 0, "prev_seal_time": "09:33", "is_sec_seal": False, "seal_amt_yi": 0.4, "vol_ratio": 1.1},
        {"code": "300474", "name": "景嘉微", "lb": 1, "gap": 5.2, "board": "AI算力", "board_yz": 0, "board_rank": 1, "open_count": 0, "prev_seal_time": "09:42", "limit_pct": 20.0, "vol_ratio": 1.4},
        {"code": "000721", "name": "西安饮食", "lb": 5, "gap": 9.99, "board": "食品消费", "board_yz": 2, "board_rank": 1, "open_count": 0, "open_type": "一字", "prev_seal_time": "09:25", "is_sec_seal": True, "seal_amt_yi": 2.5},
        {"code": "603123", "name": "翠微股份", "lb": 2, "gap": -3.8, "board": "数字经济", "board_yz": 0, "board_rank": 3, "open_count": 2, "is_broken_yesterday": True, "prev_pct": -2.1},
    ]
    daban_res = evaluate_daban_candidates(candidates, emo_ctx, board_cycles, cfg)
    auction_res = build_auction_plan(candidates, emo_stage, ["商业航天", "AI算力"], {"000721": 1, "600118": 4}, cfg)
    state = load_state(d_root, cfg)
    risk = PaperRiskGuard(cfg).evaluate(
        nav=state["nav"],
        peak_nav=state["peak_nav"],
        loss_streak=state["loss_streak"],
        emo_stage=emo_stage,
        open_positions=len(state.get("positions", [])),
        holding_days=0,
    )

    return {
        "mode": "demo",
        "date": today,
        "lastSession": t_minus_1,
        "_age": 0,
        "_fail": 0,
        "guard": {"ok": True, "date": today, "kind": "demo", "at": datetime.now(TZ).strftime("%H:%M:%S"), "problems": ["当前为演示预览，点击右上角「刷新实盘」联网获取最新行情"]},
        "emo": emo_ctx,
        "risk": {
            "can_trade": risk.can_trade,
            "level": risk.level,
            "allowed_pos_pct": round(risk.allowed_pos_pct * 100, 1),
            "drawdown_pct": risk.drawdown_pct,
            "loss_streak": risk.loss_streak,
            "holding_days_warn": risk.holding_days_warn,
            "reasons": risk.reasons,
            "capital": cfg["paper"]["capital"],
        },
        "paperState": state,
        "daban": {"date": today, "base_day": t_minus_1, **daban_res},
        "plan": {"date": today, **auction_res},
        "boardCycle": {
            "date": today,
            "caliber": "东财15m快照(演示)",
            "items": [{"name": k, **v} for k, v in board_cycles.items()],
        },
        "fundCycle": {"date": today, "stage": "分歧", "net_yi": 18.4, "streak": 1, "partial": False},
        "briefing": "## 盘前简报（演示预览模式）\n- 情绪阶段：" + emo_stage + "（涨停 68 / 跌停 4 / 最高板 5）\n- 纪律闸门：" + "；".join(risk.reasons) + "\n- 提示：点击顶部「刷新实盘」即可联网抓取东财/新浪最新实盘数据。",
    }


def make_handler(
    root: Path | None = None,
    demo: bool = False,
    scheduler: AStockScheduler | None = None,
    watch_mgr: SealWatchManager | None = None,
):
    d_root = resolve_data_root(root)
    b_root = bundle_root()
    w_mgr = watch_mgr or SealWatchManager(d_root)
    sched = scheduler or AStockScheduler(d_root, watch_mgr=w_mgr)
    runtime_state = {"force_demo": demo}

    def _find_static(rel: str) -> Path | None:
        for base in (d_root, b_root):
            p = base / rel
            if p.exists():
                return p
        return None

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            return

        def _send(self, code: int, ctype: str, body: bytes) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, code: int, obj: Any) -> None:
            self._send(code, "application/json; charset=utf-8", json.dumps(obj, ensure_ascii=False).encode("utf-8"))

        def _read_body_json(self) -> dict[str, Any]:
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if n <= 0:
                    return {}
                raw = self.rfile.read(n).decode("utf-8")
                return json.loads(raw) if raw else {}
            except Exception:
                return {}

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
                f = _find_static("hot/index.html")
                return self._send(200, "text/html; charset=utf-8", f.read_bytes()) if f else self._send(404, "text/plain", b"Not found")
            if path == "/data.json":
                payload = build_demo_payload(d_root) if runtime_state["force_demo"] else (assemble_live_payload(d_root) or build_demo_payload(d_root))
                payload["scheduler"] = sched.status()
                payload["watch"] = w_mgr.status()
                return self._send_json(200, payload)
            if path == "/api/status":
                cfg = load_strategy(d_root / "astock/config/strategy.json")
                return self._send_json(200, {
                    "ok": True,
                    "force_demo": runtime_state["force_demo"],
                    "data_dir": str(d_root),
                    "scheduler": sched.status(),
                    "watch": w_mgr.status(),
                    "paper": load_state(d_root, cfg),
                })
            if path == "/api/config":
                feeds_p = d_root / "astock/config/feeds.json"
                feeds = _read_json(feeds_p) or {}
                return self._send_json(200, {"ok": True, "feeds": feeds, "data_dir": str(d_root)})
            if path == "/changelog.json":
                f = _find_static("hot/changelog.json")
                return self._send(200, "application/json; charset=utf-8", f.read_bytes()) if f else self._send_json(200, [])
            if path == "/sw.js":
                f = _find_static("hot/sw.js")
                return self._send(200, "application/javascript; charset=utf-8", f.read_bytes()) if f else self._send(404, "text/plain", b"")
            if path == "/manifest.webmanifest":
                f = _find_static("hot/manifest.webmanifest")
                return self._send(200, "application/manifest+json; charset=utf-8", f.read_bytes()) if f else self._send(404, "text/plain", b"")
            self._send(404, "text/plain", b"Not found")

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            body = self._read_body_json()

            if path == "/api/run":
                task = str(body.get("task", "sync"))
                res = sched.run_task_now(task)
                if res.get("ok"):
                    runtime_state["force_demo"] = False
                return self._send_json(200, res)

            if path == "/api/watch":
                action = str(body.get("action", "start"))
                if action == "stop":
                    st = w_mgr.stop()
                else:
                    st = w_mgr.start(ignore_cutoff=bool(body.get("ignore_cutoff", True)))
                return self._send_json(200, {"ok": True, "watch": st})

            if path == "/api/mode":
                m = str(body.get("mode", "auto"))
                runtime_state["force_demo"] = (m == "demo")
                return self._send_json(200, {"ok": True, "force_demo": runtime_state["force_demo"]})

            if path == "/api/test_feeds":
                return self._send_json(200, run_feed_checks(d_root))

            if path == "/api/paper/buy":
                code = str(body.get("code", "")).strip()
                name = str(body.get("name", "")).strip() or code
                price = float(body.get("price", 0.0) or 0.0)
                if not code or price <= 0:
                    try:
                        q = fetch_quotes([code]).get(code, {})
                        price = float(q.get("last") or q.get("open") or 0.0)
                        name = q.get("name") or name
                    except Exception:
                        pass
                if not code or price <= 0:
                    return self._send_json(400, {"ok": False, "reason": "请输入有效股票代码与价格"})
                close_d = _read_json(d_root / "hot/close.json") or {}
                emo_stage = str(body.get("emo_stage") or close_d.get("stage") or "分歧")
                res = paper_buy(d_root, code, name, price, emo_stage)
                return self._send_json(200, res)

            if path == "/api/paper/eod":
                prices: dict[str, float] = body.get("prices") or {}
                cfg = load_strategy(d_root / "astock/config/strategy.json")
                state = load_state(d_root, cfg)
                if not prices and state.get("positions"):
                    codes = [p["code"] for p in state["positions"]]
                    try:
                        quotes = fetch_quotes(codes)
                        prices = {c: float(q.get("last", 0)) for c, q in quotes.items() if float(q.get("last", 0)) > 0}
                    except Exception:
                        pass
                new_state = paper_eod(d_root, prices)
                return self._send_json(200, {"ok": True, "state": new_state})

            if path == "/api/paper/reset":
                cfg = load_strategy(d_root / "astock/config/strategy.json")
                cap = float(cfg.get("paper", {}).get("capital", 20000))
                st = {"cash": cap, "peak_nav": cap, "nav": cap, "loss_streak": 0, "positions": []}
                save_state(d_root, st)
                return self._send_json(200, {"ok": True, "state": st})

            if path == "/api/config":
                feeds_p = d_root / "astock/config/feeds.json"
                feeds_p.parent.mkdir(parents=True, exist_ok=True)
                cur = _read_json(feeds_p) or {}
                if "ths_cookie" in body:
                    cur["ths_cookie"] = str(body["ths_cookie"]).strip()
                if "ths_hexin_v" in body:
                    cur["ths_hexin_v"] = str(body["ths_hexin_v"]).strip()
                if "notify" in body and isinstance(body["notify"], dict):
                    cur.setdefault("notify", {}).update(body["notify"])
                feeds_p.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
                return self._send_json(200, {"ok": True, "feeds": cur})

            self._send_json(404, {"ok": False, "error": "Unknown API endpoint"})

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="A-share dashboard server")
    parser.add_argument("--host", default=os.environ.get("ASTOCK_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("ASTOCK_PORT", "8899")))
    parser.add_argument("--demo", action="store_true", help="Serve live demo data computed from rebuilt strategy")
    parser.add_argument("--no-scheduler", action="store_true", help="Disable background scheduler")
    args = parser.parse_args()

    d_root = bootstrap_data_dir()
    w_mgr = SealWatchManager(d_root)
    sched = AStockScheduler(d_root, watch_mgr=w_mgr)
    if not args.no_scheduler:
        sched.start(auto_initial_sync=not args.demo)

    srv = ThreadingHTTPServer((args.host, args.port), make_handler(d_root, demo=args.demo, scheduler=sched, watch_mgr=w_mgr))
    print(f"Serving A-share dashboard on http://{args.host}:{args.port} (demo={args.demo}, data={d_root})")
    srv.serve_forever()


if __name__ == "__main__":
    main()
