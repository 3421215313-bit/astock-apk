"""Veto reason ledger for auditing potential false negatives."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

FIELDS = ["日期", "代码", "名称", "连板", "竞价涨幅", "否决原因", "T0收盘涨", "T1涨幅", "T2涨幅"]


def record_vetoes(csv_path: Path, date_str: str, vetoed: list[dict[str, Any]]) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    exists = csv_path.exists()
    with csv_path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if not exists:
            writer.writeheader()
        for v in vetoed:
            if not v.get("veto"):
                continue
            writer.writerow({
                "日期": date_str,
                "代码": v.get("code", ""),
                "名称": v.get("name", ""),
                "连板": v.get("lb", 0),
                "竞价涨幅": v.get("gap", 0.0),
                "否决原因": v["veto"],
                "T0收盘涨": "",
                "T1涨幅": "",
                "T2涨幅": "",
            })
