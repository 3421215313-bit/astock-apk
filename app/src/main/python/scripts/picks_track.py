"""Picks tracking with decomposed pickScore columns (基础分/阶段分/榜单分/合计分)."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

FIELDS = [
    "日期", "代码", "名称", "连板", "竞价涨幅", "个股阶段", "核心",
    "基础分", "阶段分", "榜单分", "合计分", "榜单位次", "板块一字数",
    "T1涨幅", "T3涨幅",
]


def record_picks(csv_path: Path, date_str: str, picks: list[dict[str, Any]]) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    exists = csv_path.exists()
    with csv_path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if not exists:
            writer.writeheader()
        for p in picks:
            writer.writerow({
                "日期": date_str,
                "代码": p.get("code", ""),
                "名称": p.get("name", ""),
                "连板": p.get("lb", 0),
                "竞价涨幅": p.get("gap", 0.0),
                "个股阶段": p.get("stock_stage", ""),
                "核心": p.get("core", ""),
                "基础分": p.get("pickBase", ""),
                "阶段分": p.get("stageBonus", ""),
                "榜单分": p.get("top10Bonus", ""),
                "合计分": p.get("pickScore", ""),
                "榜单位次": p.get("top10rk") or "",
                "板块一字数": p.get("board_yz", 0),
                "T1涨幅": "",
                "T3涨幅": "",
            })
