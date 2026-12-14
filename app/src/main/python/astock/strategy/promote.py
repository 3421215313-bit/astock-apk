"""Promotion score (1->2 and 2->3) for daban ranking."""
from __future__ import annotations

from typing import Any


def score_promote(
    lb: int,
    seal_time: str = "10:00",
    open_count: int = 0,
    core_tier: str = "普通",
    board_inflow: bool = False,
    is_sector_leader: bool = False,
    cfg: dict[str, Any] | None = None,
) -> tuple[float, str, str]:
    """
    晋级分（一进二 / 二进三）：
    只挑头部 1-3 只；中低档无区分度。
    """
    p_cfg = (cfg or {}).get("promote", {})
    score = 0.0
    reasons: list[str] = []

    if lb == 1:
        w = p_cfg.get("one_to_two", {})
        if seal_time <= "09:35":
            pts = float(w.get("early_seal_bonus", 2.0))
            score += pts
            reasons.append(f"早封+{pts:g}")
        if open_count == 0:
            pts = float(w.get("zero_open_bonus", 1.5))
            score += pts
            reasons.append(f"零开板+{pts:g}")
        if core_tier == "核心":
            pts = float(w.get("core_bonus", 1.5))
            score += pts
            reasons.append(f"核心+{pts:g}")
        if board_inflow:
            pts = float(w.get("board_flow_bonus", 1.0))
            score += pts
            reasons.append(f"板块流入+{pts:g}")
        tag = "一进二头部" if score >= 5 else "一进二中低"
    elif lb == 2:
        w = p_cfg.get("two_to_three", {})
        if open_count == 0 and seal_time <= "10:00":
            pts = float(w.get("clean_seal_bonus", 2.0))
            score += pts
            reasons.append(f"干净封板+{pts:g}")
        if core_tier == "核心":
            pts = float(w.get("core_bonus", 2.0))
            score += pts
            reasons.append(f"核心+{pts:g}")
        if board_inflow:
            pts = float(w.get("board_flow_bonus", 1.5))
            score += pts
            reasons.append(f"板块流入+{pts:g}")
        if is_sector_leader:
            pts = float(w.get("sector_leader_bonus", 1.5))
            score += pts
            reasons.append(f"板块领涨+{pts:g}")
        tag = "二进三头部" if score >= 6 else "二进三中低"
    else:
        tag = f"{lb}板高标"
        if core_tier == "核心":
            score += 2.0
            reasons.append("高标核心+2")
        if board_inflow:
            score += 1.0
            reasons.append("板块流入+1")

    return round(score, 2), tag, " ".join(reasons) if reasons else "基础档"
