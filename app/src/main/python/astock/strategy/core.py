"""Core stock identification (核心 / 跟风 / 普通)."""
from __future__ import annotations


def classify_core(
    lb: int,
    market_max_lb: int,
    board_rank: int = 99,
    open_count: int = 0,
    is_first_seal_in_board: bool = False,
) -> str:
    """
    按全市场/板块地位 + 一致性判定 核心 / 跟风 / 普通。
    """
    if lb >= max(2, market_max_lb) or (board_rank == 1 and lb >= 2 and open_count <= 1):
        return "核心"
    if board_rank <= 3 or is_first_seal_in_board:
        return "跟风"
    return "普通"
