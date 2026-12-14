"""One-click connectivity check for Eastmoney, Sina, and THS feeds."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from astock.checks import last_trading_day
from astock.feeds.eastmoney import fetch_board_flow, fetch_zt_pool
from astock.feeds.sina import fetch_quotes
from astock.feeds.ths import fetch_block_top
from astock.storage import get_tz, resolve_data_root

TZ = get_tz()


def run_feed_checks(root: Path | None = None) -> dict[str, Any]:
    d_root = resolve_data_root(root)
    ymd = last_trading_day(datetime.now(TZ)).replace("-", "")
    items: list[dict[str, Any]] = []
    ok_all = True

    for name, fn in (
        ("新浪行情快照(600118)", lambda: fetch_quotes(["600118"])),
        (f"东财涨停池({ymd})", lambda: fetch_zt_pool(ymd)),
        ("东财板块资金快照", fetch_board_flow),
        (f"同花顺风口板块({ymd})", lambda: fetch_block_top(ymd, root=d_root)),
    ):
        try:
            res = fn()
            items.append({"name": name, "ok": True, "detail": f"正常 ({len(res)} 条)"})
        except Exception as exc:
            ok_all = False
            items.append({"name": name, "ok": False, "detail": str(exc)})
    return {"ok": ok_all, "items": items}


def main() -> int:
    res = run_feed_checks()
    for it in res["items"]:
        mark = "✅" if it["ok"] else "❌"
        print(f"{mark} {it['name']}: {it['detail']}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
