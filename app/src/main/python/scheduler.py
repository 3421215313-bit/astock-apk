"""Built-in Android background scheduler replacing Linux crontab + cron_watchdog."""
from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from astock.checks import last_trading_day, load_holidays, run_health
from astock.storage import get_tz, resolve_data_root
from scripts.auction_pipeline import run_auction
from scripts.close_pipeline import run_close
from scripts.daban_seal_watch import SealWatchManager

TZ = get_tz()


class AStockScheduler:
    def __init__(self, root: Path | None = None, watch_mgr: SealWatchManager | None = None) -> None:
        self.root = resolve_data_root(root)
        self.watch_mgr = watch_mgr or SealWatchManager(self.root)
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._last_event: str = "等待调度"
        self._last_error: str = ""
        self._busy_task: str = ""

    def is_trading_day(self, dt: datetime | None = None) -> bool:
        now = dt or datetime.now(TZ)
        if now.weekday() >= 5:
            return False
        holidays = load_holidays(self.root)
        return now.strftime("%Y-%m-%d") not in holidays

    def _stamp_exists(self, slot: str, ymd: str) -> bool:
        return (self.root / "hot" / f".slot_{slot}_{ymd}").exists()

    def _write_stamp(self, slot: str, ymd: str, note: str) -> None:
        p = self.root / "hot" / f".slot_{slot}_{ymd}"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(note, encoding="utf-8")

    def run_task_now(self, task: str) -> dict[str, Any]:
        with self._lock:
            self._busy_task = task
        try:
            if task == "auction":
                res = run_auction(self.root, live=True, notify=True)
                self._last_event = f"竞价抓取完成 ({datetime.now(TZ).strftime('%H:%M:%S')})"
                self._last_error = ""
                return {"ok": True, "task": task, "summary": f"可打 {len(res['daban']['rows'])} 只"}
            if task == "noon":
                st = run_close(self.root, mode="noon", live=True)
                self._last_event = f"午间快照完成 ({datetime.now(TZ).strftime('%H:%M:%S')})"
                self._last_error = ""
                return {"ok": st["ok"], "task": task, "guard": st}
            if task in ("close", "sync"):
                st = run_close(self.root, mode="close", live=True)
                self._last_event = f"收盘全链路完成 ({datetime.now(TZ).strftime('%H:%M:%S')})"
                self._last_error = ""
                return {"ok": st["ok"], "task": task, "guard": st}
            if task == "preview":
                st = run_close(self.root, mode="preview", live=True)
                self._last_event = f"盘后校验完成 ({datetime.now(TZ).strftime('%H:%M:%S')})"
                self._last_error = ""
                return {"ok": st["ok"], "task": task, "guard": st}
            if task == "health":
                ok, msgs = run_health(self.root)
                self._last_event = f"健康自检({'通过' if ok else '告警'})"
                self._last_error = ""
                return {"ok": ok, "task": task, "messages": msgs}
            return {"ok": False, "error": f"未知任务: {task}"}
        except Exception as exc:
            self._last_error = str(exc)
            return {"ok": False, "task": task, "error": str(exc)}
        finally:
            with self._lock:
                self._busy_task = ""

    def tick(self, now: datetime | None = None) -> list[str]:
        dt = now or datetime.now(TZ)
        if not self.is_trading_day(dt):
            return []

        ymd = dt.strftime("%Y%m%d")
        hhmmss = dt.strftime("%H:%M:%S")
        triggered: list[str] = []

        if "09:26:10" <= hhmmss <= "09:55:00" and not self._stamp_exists("092610", ymd):
            res = self.run_task_now("auction")
            if res.get("ok"):
                self._write_stamp("092610", ymd, f"android_sched:{dt.isoformat()}")
                triggered.append("092610")

        if "09:26:30" <= hhmmss <= "09:59:30" and not self.watch_mgr.is_running():
            if (self.root / "hot/daban926.json").exists():
                self.watch_mgr.start(ignore_cutoff=False)
                triggered.append("092630_watch")

        if "11:35:00" <= hhmmss <= "12:55:00" and not self._stamp_exists("1135", ymd):
            res = self.run_task_now("noon")
            if res.get("ok"):
                self._write_stamp("1135", ymd, f"android_sched:{dt.isoformat()}")
                triggered.append("1135")

        if "15:05:00" <= hhmmss <= "15:35:00" and not self._stamp_exists("1505", ymd):
            res = self.run_task_now("close")
            if res.get("ok"):
                self._write_stamp("1505", ymd, f"android_sched:{dt.isoformat()}")
                triggered.append("1505")

        if "15:36:00" <= hhmmss <= "15:59:00" and not self._stamp_exists("1536", ymd):
            res = self.run_task_now("preview")
            if res.get("ok"):
                self._write_stamp("1536", ymd, f"android_sched:{dt.isoformat()}")
                triggered.append("1536")

        if "16:00:00" <= hhmmss <= "16:30:00" and not self._stamp_exists("1600", ymd):
            self.run_task_now("health")
            self._write_stamp("1600", ymd, f"android_sched:{dt.isoformat()}")
            triggered.append("1600")

        return triggered

    def initial_sync_if_needed(self) -> None:
        close_f = self.root / "hot/close.json"
        if not close_f.exists():
            self.run_task_now("sync")

    def start(self, auto_initial_sync: bool = True) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()

        def _loop() -> None:
            if auto_initial_sync:
                self.initial_sync_if_needed()
            while not self._stop_event.is_set():
                try:
                    self.tick()
                except Exception as exc:
                    self._last_error = str(exc)
                self._stop_event.wait(10.0)

        self._thread = threading.Thread(target=_loop, name="AStockSchedulerThread", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def status(self) -> dict[str, Any]:
        now = datetime.now(TZ)
        return {
            "running": self._thread is not None and self._thread.is_alive(),
            "now": now.strftime("%Y-%m-%d %H:%M:%S"),
            "is_trading_day": self.is_trading_day(now),
            "last_session": last_trading_day(now),
            "busy_task": self._busy_task,
            "last_event": self._last_event,
            "last_error": self._last_error,
        }
