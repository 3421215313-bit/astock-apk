"""Close-chain fallback watchdog daemon (cron_watchdog.py)."""
from __future__ import annotations

import subprocess
import time
from datetime import datetime
from pathlib import Path

from astock.storage import get_tz, resolve_data_root

TZ = get_tz()

WATCH_SLOTS: list[tuple[str, str, int, list[str]]] = [
    ("1135", "11:38:30", 180, ["python3", "scripts/close_pipeline.py", "--mode", "noon"]),
    ("1505", "15:08:30", 300, ["python3", "scripts/close_pipeline.py", "--mode", "close"]),
    ("1536", "15:39:00", 300, ["python3", "scripts/close_pipeline.py", "--mode", "preview"]),
]


def run_once(root: Path | None = None, now: datetime | None = None) -> list[str]:
    d_root = resolve_data_root(root)
    dt = now or datetime.now(TZ)
    if dt.weekday() >= 5:
        return []
    ymd = dt.strftime("%Y%m%d")
    hhmmss = dt.strftime("%H:%M:%S")
    triggered: list[str] = []

    for slot, trigger_after, _, cmd in WATCH_SLOTS:
        stamp = d_root / "hot" / f".slot_{slot}_{ymd}"
        if hhmmss >= trigger_after and not stamp.exists():
            subprocess.run(cmd, cwd=d_root, check=False)
            stamp.parent.mkdir(parents=True, exist_ok=True)
            stamp.write_text(f"watchdog:{dt.isoformat()}", encoding="utf-8")
            triggered.append(slot)
    return triggered


def main() -> None:
    root = resolve_data_root()
    while True:
        run_once(root)
        time.sleep(60)


if __name__ == "__main__":
    main()
