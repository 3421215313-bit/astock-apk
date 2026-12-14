"""Stock 6-tier stage classification (T-1 close caliber)."""
from __future__ import annotations

from typing import Any

STAGES = ("启动", "发酵", "分歧", "高潮", "退潮", "冰点")


def classify_stock_stage(
    lb: int,
    open_count: int = 0,
    is_broken_yesterday: bool = False,
    prev_pct: float = 0.0,
    vol_ratio: float = 1.0,
    is_limit_down_prev: bool = False,
    cfg: dict[str, Any] | None = None,
) -> tuple[str, float]:
    """
    个股六档纯函数（T-1 收盘口径）：
    启动 / 发酵 / 分歧 / 高潮 / 退潮 / 冰点
    """
    if is_limit_down_prev or (is_broken_yesterday and prev_pct <= -5.0):
        stage = "冰点"
    elif is_broken_yesterday or prev_pct < 0:
        stage = "退潮"
    elif lb >= 5 and open_count == 0 and vol_ratio <= 1.2:
        stage = "高潮"
    elif open_count >= 2 or (lb >= 3 and vol_ratio >= 1.8):
        stage = "分歧"
    elif 2 <= lb <= 4 and open_count <= 1:
        stage = "发酵"
    else:
        stage = "启动"

    bonus_map = (cfg or {}).get("stock_stage", {}).get("bonus", {})
    default_bonus = {
        "启动": 2.0,
        "发酵": 1.5,
        "分歧": -0.5,
        "高潮": -1.5,
        "退潮": -3.0,
        "冰点": -9.0,
    }
    bonus = float(bonus_map.get(stage, default_bonus[stage]))
    return stage, bonus
