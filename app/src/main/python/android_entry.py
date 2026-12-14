"""Android APK entry point called from Kotlin BackendManager via Chaquopy."""
from __future__ import annotations

import os
import threading
from http.server import ThreadingHTTPServer
from typing import Any

from astock.notify import register_android_notifier
from astock.storage import bootstrap_data_dir
from scheduler import AStockScheduler
from scripts.daban_seal_watch import SealWatchManager
from server import make_handler

_LOCK = threading.Lock()
_SERVER: ThreadingHTTPServer | None = None
_SCHEDULER: AStockScheduler | None = None
_WATCH_MGR: SealWatchManager | None = None
_BOUND_URL: str = ""


def set_android_notifier(callback: Any) -> None:
    if callback is None:
        register_android_notifier(None)
    else:
        register_android_notifier(lambda title, body: bool(callback.onAlert(str(title), str(body))))


def start_backend(files_dir: str, host: str = "127.0.0.1", port: int = 8899) -> str:
    global _SERVER, _SCHEDULER, _WATCH_MGR, _BOUND_URL

    with _LOCK:
        if _SERVER is not None and _BOUND_URL:
            return _BOUND_URL

        os.environ["ASTOCK_DATA_DIR"] = files_dir
        d_root = bootstrap_data_dir(files_dir)

        _WATCH_MGR = SealWatchManager(d_root)
        _SCHEDULER = AStockScheduler(d_root, watch_mgr=_WATCH_MGR)
        _SCHEDULER.start(auto_initial_sync=True)

        handler = make_handler(d_root, demo=False, scheduler=_SCHEDULER, watch_mgr=_WATCH_MGR)
        try:
            srv = ThreadingHTTPServer((host, port), handler)
        except OSError:
            srv = ThreadingHTTPServer((host, 0), handler)
        srv.daemon_threads = True
        actual_port = srv.server_address[1]
        _SERVER = srv
        _BOUND_URL = f"http://{host}:{actual_port}"

        t = threading.Thread(target=srv.serve_forever, name="AStockHttpServer", daemon=True)
        t.start()
        return _BOUND_URL


def stop_backend() -> None:
    global _SERVER, _SCHEDULER, _WATCH_MGR, _BOUND_URL
    with _LOCK:
        if _WATCH_MGR is not None:
            _WATCH_MGR.stop()
        if _SCHEDULER is not None:
            _SCHEDULER.stop()
        if _SERVER is not None:
            _SERVER.shutdown()
            _SERVER.server_close()
        _SERVER = None
        _SCHEDULER = None
        _WATCH_MGR = None
        _BOUND_URL = ""
