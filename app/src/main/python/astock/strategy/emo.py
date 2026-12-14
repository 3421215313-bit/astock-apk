"""Market emotion v3 classification and daban mode gating."""
from __future__ import annotations

from typing import Any


def _percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = (len(s) - 1) * q
    lo = int(idx)
    hi = min(lo + 1, len(s) - 1)
    frac = idx - lo
    return s[lo] * (1 - frac) + s[hi] * frac


def classify_emo_v3(
    zt_count: int,
    dt_count: int,
    max_board: int,
    history_zt_20d: list[int] | None = None,
    cfg: dict[str, Any] | None = None,
) -> str:
    """
    情绪 v3：高潮判断提前到冰点之前。
    (涨停>=80 且 跌停<=10) 或 最高板>=7 或 涨停>=近20日p90*1.15 -> 高潮
    否则依次判断 冰点 / 发酵 / 启动 / 退潮 / 分歧。
    """
    c = (cfg or {}).get("emo_v3", {})
    p90 = _percentile([float(x) for x in (history_zt_20d or [])], 0.90)
    climax_p90 = p90 * c.get("climax_p90_mult", 1.15) if p90 > 0 else float("inf")

    if (
        (zt_count >= c.get("climax_zt_ge", 80) and dt_count <= c.get("climax_dt_le", 10))
        or max_board >= c.get("climax_max_board_ge", 7)
        or zt_count >= climax_p90
    ):
        return "高潮"
    if zt_count <= c.get("ice_zt_le", 25) or dt_count >= c.get("ice_dt_ge", 25):
        return "冰点"
    if zt_count >= c.get("ferment_zt_ge", 55) and dt_count <= 10:
        return "发酵"
    if zt_count >= c.get("start_zt_ge", 40) and max_board >= 3:
        return "启动"
    if dt_count > zt_count * 0.4 or max_board <= 2:
        return "退潮"
    return "分歧"


def daban_mode(
    emo_stage: str,
    zt_count: int,
    max_board: int,
    prev_seal_rate: float = 100.0,
    prev_fried_count: int = 0,
    cfg: dict[str, Any] | None = None,
) -> tuple[str, list[str]]:
    """
    打板情绪档硬约束 + 乌江望月降级：
    - 弱：退潮/冰点 或 涨停<35
    - 中：分歧/高潮 或 涨停 35-59（高潮日封顶中档）
    - 强：发酵/启动 且 涨停>=60 且 最高板>=4
    - 乌江望月降级：昨日封板率<50% 或 炸板>=60 时降一档（强->中, 中->弱）
    """
    c = (cfg or {}).get("emo_v3", {})
    reasons: list[str] = []

    if emo_stage in ("退潮", "冰点") or zt_count < c.get("weak_zt_lt", 35):
        mode = "弱"
        reasons.append(f"基础弱档({emo_stage}/涨停{zt_count})")
    elif emo_stage in ("发酵", "启动") and zt_count >= c.get("mid_zt_lt", 60) and max_board >= c.get("strong_max_board_ge", 4):
        mode = "强"
        reasons.append(f"基础强档({emo_stage}/涨停{zt_count}/最高{max_board}板)")
    else:
        mode = "中"
        reasons.append(f"基础中档({emo_stage}/涨停{zt_count})")

    if emo_stage == "高潮" and mode == "强":
        mode = "中"
        reasons.append("高潮日封顶中档")

    if prev_seal_rate < c.get("downgrade_prev_seal_lt", 50.0) or prev_fried_count >= c.get("downgrade_prev_fried_ge", 60):
        if mode == "强":
            mode = "中"
            reasons.append(f"乌江望月降级(强->中: 封板率{prev_seal_rate:.1f}%/炸板{prev_fried_count})")
        elif mode == "中":
            mode = "弱"
            reasons.append(f"乌江望月降级(中->弱: 封板率{prev_seal_rate:.1f}%/炸板{prev_fried_count})")

    return mode, reasons
