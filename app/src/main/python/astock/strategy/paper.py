"""Paper trading & personal discipline risk gate."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RiskStatus:
    can_trade: bool
    level: str  # OK / WARN / HALT
    allowed_pos_pct: float
    reasons: list[str]
    drawdown_pct: float
    loss_streak: int
    holding_days_warn: bool


class PaperRiskGuard:
    """
    个人风控纪律红绿灯：
    - 连亏 2 笔压仓到 10%
    - 连亏 3 笔停手
    - 回撤 >=10% 减半，>=15% 停手
    - 持仓第 2-3 天未走强强制预警（历史交割单亏损重灾区）
    """

    def __init__(self, cfg: dict[str, Any]) -> None:
        self.p = cfg.get("paper", {})

    def evaluate(
        self,
        nav: float,
        peak_nav: float,
        loss_streak: int,
        emo_stage: str,
        open_positions: int = 0,
        holding_days: int = 0,
    ) -> RiskStatus:
        dd = max(0.0, (peak_nav - nav) / peak_nav) if peak_nav > 0 else 0.0
        base_pos = float(self.p.get("STAGE_POS", {}).get(emo_stage, self.p.get("pos_pct_default", 0.10)))
        reasons: list[str] = []
        can_trade = True
        level = "OK"

        if dd >= float(self.p.get("dd_halt", 0.15)):
            can_trade = False
            level = "HALT"
            base_pos = 0.0
            reasons.append(f"回撤 {dd*100:.1f}% ≥ 15% 停手线")
        elif dd >= float(self.p.get("dd_warn", 0.10)):
            level = "WARN"
            base_pos *= 0.5
            reasons.append(f"回撤 {dd*100:.1f}% ≥ 10% 减半仓")

        if loss_streak >= int(self.p.get("loss_streak_halt", 3)):
            can_trade = False
            level = "HALT"
            base_pos = 0.0
            reasons.append(f"连亏 {loss_streak} 笔触发停手")
        elif loss_streak >= int(self.p.get("loss_streak_reduce", 2)) and can_trade:
            if level == "OK":
                level = "WARN"
            base_pos = min(base_pos, 0.10)
            reasons.append(f"连亏 {loss_streak} 笔压仓至 10%")

        if open_positions >= int(self.p.get("max_holdings", 1)) and can_trade:
            can_trade = False
            if level == "OK":
                level = "WARN"
            reasons.append(f"已达持仓上限 {open_positions} 只")

        holding_warn = holding_days in (2, 3)
        if holding_warn:
            reasons.append(f"当前持仓第 {holding_days} 天（历史亏损重灾区，严格按次日规则退出）")

        return RiskStatus(
            can_trade=can_trade,
            level=level,
            allowed_pos_pct=round(base_pos, 4),
            reasons=reasons or ["纪律正常，按计划执行"],
            drawdown_pct=round(dd * 100, 2),
            loss_streak=loss_streak,
            holding_days_warn=holding_warn,
        )

    def should_exit(
        self,
        entry_price: float,
        open_price: float,
        last_price: float,
        is_close_time: bool = False,
    ) -> tuple[bool, str, float]:
        """
        卖出铁律：
        1. 跳空低开或盘中触及 -3% 止损（跳空按开盘价成交）
        2. 次日高开 >= 1% 竞价卖出
        3. 否则次日收盘卖出
        """
        stop_pct = float(self.p.get("stop_loss_pct", -0.03))
        gap_sell = float(self.p.get("next_day_gap_sell_pct", 0.01))
        open_ret = (open_price - entry_price) / entry_price
        if open_ret <= stop_pct:
            return True, "跳空触及止损线（按开盘价）", open_price
        if open_ret >= gap_sell:
            return True, f"次日高开 {open_ret*100:.2f}% ≥ 1% 竞价卖", open_price
        cur_ret = (last_price - entry_price) / entry_price
        if cur_ret <= stop_pct:
            return True, "盘中触及 -3% 止损", last_price
        if is_close_time:
            return True, "次日未高开≥1%，收盘卖出", last_price
        return False, "持有观察", last_price
