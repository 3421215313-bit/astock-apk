"""Local history readers for emo_daily.csv, kline_daily.json, and chip_meta.json."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any


def load_emo_history_zt(root: Path, limit: int = 20) -> list[int]:
    p = root / "records/emo_daily.csv"
    if not p.exists():
        return []
    vals: list[int] = []
    with p.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                vals.append(int(row.get("zt_count", 0) or 0))
            except ValueError:
                continue
    return vals[-limit:]


def append_emo_daily(root: Path, row: dict[str, Any]) -> None:
    p = root / "records/emo_daily.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    fields = ["date", "stage", "zt_count", "zb_count", "dt_count", "max_board"]
    existing: list[dict[str, str]] = []
    if p.exists():
        with p.open("r", encoding="utf-8") as f:
            existing = [r for r in csv.DictReader(f) if r.get("date") != row.get("date")]
    existing.append({k: str(row.get(k, "")) for k in fields})
    with p.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(existing)


def compute_kline_chip_features(root: Path, code: str) -> dict[str, Any]:
    """从 records/kline_daily.json 计算前30日放量次数与板日量比。"""
    p = root / "records/kline_daily.json"
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}
    bars = data.get(code) or []
    if len(bars) < 6:
        return {}

    vols = [float(b.get("vol", 0) or 0) for b in bars[-31:]]
    if len(vols) < 6:
        return {}
    last_vol = vols[-1]
    prev_vols = vols[:-1]
    ma5 = sum(prev_vols[-5:]) / max(1, len(prev_vols[-5:]))
    board_vol_ratio = round(last_vol / ma5, 2) if ma5 > 0 else 1.2

    ma20 = sum(prev_vols[-20:]) / max(1, len(prev_vols[-20:]))
    vol_spikes_30d = sum(1 for v in prev_vols if ma20 > 0 and v >= ma20 * 2.2)
    return {
        "vol_spikes_30d": vol_spikes_30d,
        "board_vol_ratio": board_vol_ratio,
    }


def load_chip_meta(root: Path) -> dict[str, dict[str, Any]]:
    p = root / "records/chip_meta.json"
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}
