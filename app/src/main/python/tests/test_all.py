import json
import tempfile
import threading
import unittest
import urllib.request
from datetime import datetime
from http.server import ThreadingHTTPServer
from pathlib import Path

from astock.checks import run_doctor, run_strategy_check
from astock.config import load_strategy
from astock.execution import emit_trade_signal
from astock.feeds.eastmoney import parse_board_flow, parse_zt_pool
from astock.feeds.local_history import append_emo_daily, compute_kline_chip_features, load_emo_history_zt
from astock.feeds.sina import parse_sina_quotes
from astock.feeds.ths import parse_block_top
from astock.notify import register_android_notifier, send_notify
from astock.storage import bootstrap_data_dir, get_tz
from astock.strategy.auction import build_auction_plan
from astock.strategy.daban import evaluate_daban_candidates
from astock.strategy.emo import classify_emo_v3, daban_mode
from astock.strategy.paper import PaperRiskGuard
from scheduler import AStockScheduler
from scripts.daban_seal_watch import SealWatchManager, detect_sealed_codes
from scripts.paper_ledger import paper_buy, paper_eod
from server import assemble_live_payload, build_demo_payload, make_handler
from stale_gate import check_slot

TZ = get_tz()


class RebuiltAndroidSystemTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(__file__).resolve().parent.parent
        self.cfg = load_strategy(self.root / "astock/config/strategy.json")

    def test_doctor_and_strategy_check(self) -> None:
        ok_d, _ = run_doctor(self.root)
        ok_s, _ = run_strategy_check(self.root)
        self.assertTrue(ok_d)
        self.assertTrue(ok_s)

    def test_emo_v3_and_downgrade(self) -> None:
        self.assertEqual(classify_emo_v3(85, 5, 6, cfg=self.cfg), "高潮")
        mode, reasons = daban_mode("发酵", 70, 5, prev_seal_rate=45.0, cfg=self.cfg)
        self.assertEqual(mode, "中")
        self.assertTrue(any("乌江望月" in r for r in reasons))

    def test_daban_isolates_yizi_and_ranks_buyable_first(self) -> None:
        emo_ctx = {"stage": "发酵", "zt_count": 68, "prev_zt_count": 62, "max_board": 5}
        boards = {"商业航天": {"stage": "发酵", "em": 15.0, "up_streak": 3}}
        cands = [
            {"code": "000721", "name": "一字龙头", "lb": 5, "gap": 9.99, "board": "商业航天", "open_type": "一字"},
            {"code": "600118", "name": "可买核心", "lb": 2, "gap": 3.5, "board": "商业航天", "board_rank": 1, "prev_seal_time": "09:34"},
        ]
        res = evaluate_daban_candidates(cands, emo_ctx, boards, self.cfg)
        self.assertEqual(len(res["core_watch"]), 1)
        self.assertEqual(len(res["rows"]), 1)
        self.assertEqual(res["rows"][0]["code"], "600118")

    def test_auction_decomp_and_veto(self) -> None:
        cands = [
            {"code": "600118", "name": "正常票", "lb": 2, "gap": 3.0, "board": "商业航天", "board_yz": 1},
            {"code": "000001", "name": "排雷票", "lb": 2, "gap": 2.0, "board": "过热题材", "board_yz": 3},
        ]
        res = build_auction_plan(cands, "发酵", ["商业航天"], {"600118": 2}, self.cfg)
        self.assertEqual(len(res["picks"]), 1)
        self.assertEqual(res["vetoed"][0]["veto"], "板块一字≥3")

    def test_paper_risk_guard_and_ledger(self) -> None:
        guard = PaperRiskGuard(self.cfg)
        halt = guard.evaluate(nav=16500, peak_nav=20000, loss_streak=0, emo_stage="发酵")
        self.assertFalse(halt.can_trade)
        self.assertEqual(halt.level, "HALT")

        with tempfile.TemporaryDirectory() as tmp:
            troot = bootstrap_data_dir(Path(tmp), src_root=self.root)
            buy = paper_buy(troot, "600118", "中国卫星", 10.0, "发酵")
            self.assertTrue(buy["ok"])
            state = paper_eod(troot, {"600118": 10.5})
            self.assertGreater(state["nav"], 20000)

    def test_stale_gate_bidirectional_and_dup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t_ok = datetime(2026, 12, 14, 15, 5, 10, tzinfo=TZ)
            c1, _ = check_slot("1505", Path(tmp), now=t_ok, guard=True)
            c2, _ = check_slot("1505", Path(tmp), now=t_ok, guard=True)
            t_early = datetime(2026, 12, 14, 11, 34, 0, tzinfo=TZ)
            c3, _ = check_slot("1505", Path(tmp), now=t_early, guard=True)
            self.assertEqual(c1, 0)
            self.assertEqual(c2, 4)
            self.assertEqual(c3, 3)

    def test_android_native_notifier_bridge(self) -> None:
        received: list[tuple[str, str]] = []
        try:
            register_android_notifier(lambda t, b: received.append((t, b)) or True)
            with tempfile.TemporaryDirectory() as tmp:
                troot = bootstrap_data_dir(Path(tmp), src_root=self.root)
                ok = send_notify(troot, "秒板提醒", "中国卫星 09:33 封板", slot="092610")
                self.assertTrue(ok)
                self.assertEqual(received, [("秒板提醒", "中国卫星 09:33 封板")])
        finally:
            register_android_notifier(None)

    def test_android_storage_scheduler_and_rest_api(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            troot = bootstrap_data_dir(Path(tmp), src_root=self.root)
            self.assertTrue((troot / "astock/config/strategy.json").exists())
            self.assertTrue((troot / "astock/config/feeds.json").exists())

            watch_mgr = SealWatchManager(troot)
            sched = AStockScheduler(troot, watch_mgr=watch_mgr)
            sat = datetime(2026, 12, 12, 9, 26, 15, tzinfo=TZ)
            self.assertEqual(sched.tick(sat), [])

            srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(troot, demo=True, scheduler=sched, watch_mgr=watch_mgr))
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/data.json", timeout=5) as r:
                    data = json.loads(r.read().decode("utf-8"))
                    self.assertEqual(data["mode"], "demo")
                    self.assertIn("scheduler", data)

                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/paper/buy",
                    data=json.dumps({"code": "600118", "name": "中国卫星", "price": 10.0}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as r:
                    res = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(res["ok"])
            finally:
                srv.shutdown()
                srv.server_close()

    def test_feeds_local_history_and_execution(self) -> None:
        zt = parse_zt_pool({"data": {"pool": [{"c": "600118", "n": "中国卫星", "lbc": 2, "zbc": 0, "fbt": 93400, "fund": 120000000, "hybk": "商业航天", "p": 35200}]}})
        self.assertEqual(zt[0]["prev_seal_time"], "09:34")
        bf = parse_board_flow({"data": {"diff": [{"f14": "商业航天", "f3": 3.5, "f62": 1840000000}]}})
        self.assertEqual(bf["商业航天"]["stage"], "发酵")
        ths = parse_block_top({"data": [{"name": "商业航天", "limit_up_num": 9, "continuous_plate_num": 3, "change": 4.2}]})
        self.assertEqual(ths[0]["zt"], 9)

        sina_line = 'var hq_str_sh600118="中国卫星,10.30,10.00,11.00,11.00,10.20,11.00,0,1000,110000000,100,11.00,0,0,0,0,0,0,0,0,0,11.00";'
        quotes = parse_sina_quotes(sina_line)
        hits = detect_sealed_codes([{"code": "600118", "name": "中国卫星", "limit_pct": 10.0}], quotes, "09:34")
        self.assertEqual(len(hits), 1)

        with tempfile.TemporaryDirectory() as tmp:
            troot = bootstrap_data_dir(Path(tmp), src_root=self.root)
            append_emo_daily(troot, {"date": "2026-12-14", "stage": "发酵", "zt_count": 68, "zb_count": 10, "dt_count": 3, "max_board": 5})
            self.assertEqual(load_emo_history_zt(troot), [68])
            (troot / "records/kline_daily.json").write_text(json.dumps({"600118": [{"vol": 100}] * 25 + [{"vol": 260}]}), encoding="utf-8")
            feat = compute_kline_chip_features(troot, "600118")
            self.assertEqual(feat["board_vol_ratio"], 2.6)

            audit_blocked = emit_trade_signal(troot, {"code": "600118"}, risk_can_trade=False, allowed_pos_pct=0.0)
            self.assertEqual(audit_blocked["status"], "BLOCKED_BY_RISK")

    def test_demo_and_live_assembly(self) -> None:
        payload = build_demo_payload(self.root)
        self.assertIn("daban", payload)
        self.assertIn("risk", payload)
        self.assertTrue(payload["guard"]["ok"])
        self.assertIsNone(assemble_live_payload(self.root))


if __name__ == "__main__":
    unittest.main()
