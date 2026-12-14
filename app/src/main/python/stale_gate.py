"""Cross-platform bidirectional stale-task gate with lock and slot stamp."""
from __future__ import annotations

import argparse
import json
import sys
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from astock.storage import get_tz, resolve_data_root

TZ = get_tz()
_GATE_THREAD_LOCK = threading.Lock()

SLOTS: dict[str, tuple[str, int]] = {
    "0830": ("08:30:00", 900),
    "092430": ("09:24:30", 8),
    "0925": ("09:25:08", 8),
    "092605": ("09:26:05", 10),
    "092610": ("09:26:10", 10),
    "092630": ("09:26:30", 10),
    "0927": ("09:27:00", 10),
    "0930": ("09:30:00", 10),
    "0933": ("09:33:00", 10),
    "1135": ("11:35:00", 20),
    "1505": ("15:05:00", 40),
    "1508": ("15:08:00", 40),
    "1512": ("15:12:00", 40),
    "1530": ("15:30:00", 30),
    "1532": ("15:32:00", 30),
    "1536": ("15:36:00", 40),
    "1542": ("15:42:00", 40),
    "1600": ("16:00:00", 60),
}


@contextmanager
def _cross_platform_lock(lock_path: Path):
    with _GATE_THREAD_LOCK:
        try:
            import fcntl
            with lock_path.open("w") as lf:
                fcntl.flock(lf, fcntl.LOCK_EX)
                yield
        except ImportError:
            lock_path.touch(exist_ok=True)
            yield


def check_slot(
    slot: str,
    root: Path | None = None,
    now: datetime | None = None,
    tol_override: int | None = None,
    guard: bool = False,
) -> tuple[int, str]:
    if slot not in SLOTS:
        return 2, f"未知槽位: {slot}"

    d_root = resolve_data_root(root)
    target_str, default_tol = SLOTS[slot]
    tol = tol_override if tol_override is not None else default_tol
    dt = now or datetime.now(TZ)
    ymd = dt.strftime("%Y%m%d")
    target_dt = datetime.strptime(f"{dt.strftime('%Y-%m-%d')} {target_str}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ)
    diff = (dt - target_dt).total_seconds()

    hot_dir = d_root / "hot"
    hot_dir.mkdir(parents=True, exist_ok=True)
    lock_path = hot_dir / ".stale_gate.lock"
    stamp_path = hot_dir / f".slot_{slot}_{ymd}"
    skip_log = hot_dir / "skip_log.jsonl"

    with _cross_platform_lock(lock_path):
        if not (-tol <= diff <= tol):
            rec = {"ts": dt.isoformat(), "slot": slot, "status": "STALE", "diff_s": round(diff, 1), "tol_s": tol}
            with skip_log.open("a", encoding="utf-8") as sf:
                sf.write(json.dumps(rec, ensure_ascii=False) + "\n")
            return 3, f"STALE: 槽位 {slot} 偏差 {diff:+.1f}s 超出 ±{tol}s"

        if stamp_path.exists():
            rec = {"ts": dt.isoformat(), "slot": slot, "status": "DUP", "diff_s": round(diff, 1)}
            with skip_log.open("a", encoding="utf-8") as sf:
                sf.write(json.dumps(rec, ensure_ascii=False) + "\n")
            return 4, f"DUP: 槽位 {slot} 今日已执行"

        if guard:
            stamp_path.write_text(dt.isoformat(), encoding="utf-8")

    return 0, f"OK: 槽位 {slot} 准点放行 (偏差 {diff:+.1f}s)"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bidirectional stale task gate")
    parser.add_argument("slot", choices=sorted(SLOTS.keys()))
    parser.add_argument("--tol", type=int, default=None)
    parser.add_argument("--guard", action="store_true")
    parser.add_argument("--root", default=None)
    args = parser.parse_args(argv)

    code, msg = check_slot(args.slot, resolve_data_root(args.root), tol_override=args.tol, guard=args.guard)
    print(msg)
    return code


if __name__ == "__main__":
    sys.exit(main())
