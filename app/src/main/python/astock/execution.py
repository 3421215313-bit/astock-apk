"""Pluggable execution adapter gated by PaperRiskGuard."""
from __future__ import annotations

import csv
import json
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from .storage import get_tz, resolve_data_root

TZ = get_tz()


def emit_trade_signal(
    root: Path | None,
    signal: dict[str, Any],
    risk_can_trade: bool,
    allowed_pos_pct: float,
) -> dict[str, Any]:
    d_root = resolve_data_root(root)
    dt = datetime.now(TZ)
    rec = d_root / "records"
    rec.mkdir(parents=True, exist_ok=True)

    feeds_f = d_root / "astock/config/feeds.json"
    ex_cfg = json.loads(feeds_f.read_text(encoding="utf-8")).get("execution", {}) if feeds_f.exists() else {}
    mode = ex_cfg.get("mode", "manual_confirm")

    if not risk_can_trade or allowed_pos_pct <= 0:
        audit = {"ts": dt.isoformat(), "status": "BLOCKED_BY_RISK", "mode": mode, "signal": signal}
        with (rec / "execution_audit.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(audit, ensure_ascii=False) + "\n")
        return audit

    status = "PENDING_MANUAL_CONFIRM"
    if mode == "csv_signal":
        csv_p = d_root / ex_cfg.get("signal_csv", "records/trade_signals.csv")
        csv_p.parent.mkdir(parents=True, exist_ok=True)
        exists = csv_p.exists()
        fields = ["ts", "action", "code", "name", "price", "pos_pct", "reason"]
        with csv_p.open("a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            if not exists:
                w.writeheader()
            w.writerow({
                "ts": dt.isoformat(),
                "action": signal.get("action", "BUY"),
                "code": signal.get("code", ""),
                "name": signal.get("name", ""),
                "price": signal.get("price", ""),
                "pos_pct": round(allowed_pos_pct * 100, 1),
                "reason": signal.get("reason", ""),
            })
        status = "CSV_SIGNAL_EMITTED"
    elif mode == "webhook" and ex_cfg.get("webhook_url"):
        req = urllib.request.Request(
            ex_cfg["webhook_url"],
            data=json.dumps({**signal, "pos_pct": allowed_pos_pct}, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                status = f"WEBHOOK_{r.status}"
        except Exception as exc:
            status = f"WEBHOOK_ERR:{exc}"

    audit = {"ts": dt.isoformat(), "status": status, "mode": mode, "pos_pct": allowed_pos_pct, "signal": signal}
    with (rec / "execution_audit.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(audit, ensure_ascii=False) + "\n")
    return audit
