"""Chip cleanliness score (0-5)."""
from __future__ import annotations


def score_chip(
    vol_spikes_30d: int = 0,
    board_vol_ratio: float = 1.2,
    has_unlock_90d: bool = False,
    holder_chg_pct: float = 0.0,
    is_st: bool = False,
) -> tuple[int, str]:
    """
    筹码干净度 0-5 分：
    1. 前30日放量 <= 1 次
    2. 板日量比 < 2.5
    3. 近90天无解禁
    4. 股东户数环比 <= +10%
    5. 非 ST
    门槛：连板 >=4 分、首板 >=3 分
    """
    score = 0
    notes: list[str] = []
    if vol_spikes_30d <= 1:
        score += 1
    else:
        notes.append(f"30日放量{vol_spikes_30d}次")
    if board_vol_ratio < 2.5:
        score += 1
    else:
        notes.append(f"板日量比{board_vol_ratio:.1f}")
    if not has_unlock_90d:
        score += 1
    else:
        notes.append("90天有解禁")
    if holder_chg_pct <= 10.0:
        score += 1
    else:
        notes.append(f"股东户数+{holder_chg_pct:.1f}%")
    if not is_st:
        score += 1
    else:
        notes.append("ST")
    return score, ("，".join(notes) if notes else "筹码干净")
