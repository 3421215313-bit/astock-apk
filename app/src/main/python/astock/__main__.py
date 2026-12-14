"""CLI entry point: python3 -m astock doctor|strategy-check|freshness|health"""
from __future__ import annotations

import argparse
import sys

from .checks import run_doctor, run_freshness, run_health, run_strategy_check
from .storage import resolve_data_root


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="astock")
    parser.add_argument("cmd", choices=["doctor", "strategy-check", "freshness", "health"])
    parser.add_argument("--root", default=None, help="Workspace root directory")
    args = parser.parse_args(argv)

    root = resolve_data_root(args.root)
    fn = {
        "doctor": run_doctor,
        "strategy-check": run_strategy_check,
        "freshness": run_freshness,
        "health": run_health,
    }[args.cmd]

    ok, msgs = fn(root)
    for m in msgs:
        print(m)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
