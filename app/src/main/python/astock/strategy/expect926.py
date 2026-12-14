"""9:26 expectation table & buyability classification."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ExpectationResult:
    tier: str
    band: tuple[float, float, float]  # [Q25, median, Q75]
    prob: float  # historical re-seal probability (%)
    verdict: str  # 超预期 / 符合预期 / 不及预期
    fillable_rate: float  # historical open-buyable % (chain_replay §6)
    buyable_label: str


# Historical gap bands [Q25, median, Q75] and next-day re-seal probability
BANDS: dict[str, tuple[tuple[float, float, float], float]] = {
    "首板·普通": ((-1.2, 0.8, 3.2), 12.7),
    "首板·秒板": ((1.5, 3.8, 6.8), 24.6),
    "首板·秒板+封单≥1亿": ((3.2, 6.0, 9.5), 35.8),
    "连板·普通": ((0.5, 2.5, 5.5), 22.1),
    "连板·秒板": ((3.0, 5.8, 9.2), 38.4),
    "连板·秒板+封单≥1亿": ((5.5, 8.2, 10.0), 50.2),
}


def judge_expectation(
    gap: float,
    lb: int,
    is_sec_seal: bool = False,
    seal_amt_yi: float = 0.0,
) -> ExpectationResult:
    prefix = "连板" if lb >= 2 else "首板"
    if is_sec_seal and seal_amt_yi >= 1.0:
        tier = f"{prefix}·秒板+封单≥1亿"
    elif is_sec_seal:
        tier = f"{prefix}·秒板"
    else:
        tier = f"{prefix}·普通"

    band, prob = BANDS[tier]
    q25, _, q75 = band
    if gap >= q75:
        verdict = "超预期"
        fillable = 13.0 if lb >= 2 else 72.0
        buy_label = "多为一字·先看9:35" if lb >= 2 else "可买·等封板"
    elif gap >= q25:
        verdict = "符合预期"
        fillable = 81.0 if lb >= 2 else 98.0
        buy_label = "可买·等封板"
    else:
        verdict = "不及预期"
        fillable = 99.0
        buy_label = "放弃"

    return ExpectationResult(
        tier=tier,
        band=band,
        prob=prob,
        verdict=verdict,
        fillable_rate=fillable,
        buyable_label=buy_label,
    )
