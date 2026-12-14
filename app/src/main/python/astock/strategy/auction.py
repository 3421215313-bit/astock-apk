"""9:26 auction observation pool (makePlan + V1 control + veto tracking)."""
from __future__ import annotations

from typing import Any

from .core import classify_core
from .stock_stage import classify_stock_stage


def build_auction_plan(
    candidates: list[dict[str, Any]],
    emo_stage: str,
    dir_boards: list[str],
    top10_codes: dict[str, int],
    cfg: dict[str, Any],
) -> dict[str, Any]:
    """
    主选定位：9:26 观察池（不再直接作为竞价买入信号），
    同时输出 pickScore 拆项（基础分/阶段分/榜单分/合计分）与前20名一票否决原因。
    """
    a_cfg = cfg.get("auction", {})
    t10_cfg = cfg.get("top10", {}).get("bonus", {})
    max_yz = int(a_cfg.get("exclude_board_yz_ge", 3))
    min_gap = float(a_cfg.get("exclude_gap_lt", -3.0))
    max_gap = float(a_cfg.get("exclude_gap_ge", 7.0))

    scored: list[dict[str, Any]] = []
    vetoed: list[dict[str, Any]] = []

    for c in candidates:
        lb0 = int(c.get("lb", 0))
        pct = float(c.get("gap", 0.0))
        lim = float(c.get("limit_pct", 10.0))
        board_yz = int(c.get("board_yz", 0))
        board = c.get("board", "")
        code = c["code"]
        name = c["name"]

        stage, stage_bonus = classify_stock_stage(
            lb=lb0,
            open_count=int(c.get("open_count", 0)),
            is_broken_yesterday=bool(c.get("is_broken_yesterday", False)),
            prev_pct=float(c.get("prev_pct", 0.0)),
            vol_ratio=float(c.get("vol_ratio", 1.0)),
            cfg=cfg,
        ) if lb0 > 0 else ("无涨停史", 0.0)

        top10_rk = top10_codes.get(code)
        top10_bonus = 0.0
        if top10_rk is not None:
            if pct >= max_gap:
                top10_bonus += float(t10_cfg.get("gap_ge_7", -2.5))
            elif pct >= 0:
                top10_bonus += float(t10_cfg.get("in_list_strong", 1.0))
            else:
                top10_bonus += float(t10_cfg.get("in_list_weak", -1.5))
        if board in dir_boards:
            top10_bonus += float(t10_cfg.get("theme_in_money", 1.0))

        pick_base = round(2.0 * lb0 + pct + 1.5 * board_yz, 2)
        total = round(pick_base + stage_bonus + top10_bonus, 2)
        decomp_str = f"基础{pick_base:g}+{stage_bonus:g}+({top10_bonus:g})={total:g}"

        veto_reason = ""
        if pct >= lim - 0.5:
            veto_reason = "一字买不进"
        elif pct < min_gap:
            veto_reason = f"低开<{min_gap:g}%"
        elif board_yz >= max_yz:
            veto_reason = f"板块一字≥{max_yz}"
        elif stage in ("退潮", "冰点"):
            veto_reason = f"阶段{stage}"
        elif top10_rk is not None and pct >= max_gap:
            veto_reason = "榜单高开不追"

        row = {
            "code": code,
            "name": name,
            "lb": lb0,
            "gap": round(pct, 2),
            "board": board,
            "board_yz": board_yz,
            "stock_stage": stage,
            "core": classify_core(lb0, max(lb0, 1)),
            "pickBase": pick_base,
            "stageBonus": stage_bonus,
            "top10Bonus": round(top10_bonus, 2),
            "pickScore": total,
            "decomp": decomp_str,
            "top10rk": top10_rk,
            "veto": veto_reason,
        }
        if veto_reason:
            vetoed.append(row)
        else:
            scored.append(row)

    scored.sort(key=lambda x: -x["pickScore"])
    picks = scored[:5]

    # V1 control line
    w = a_cfg.get("V1W_STAGE", {}).get(emo_stage, {"lb": 2, "gap": 1, "heat": 1.5, "high": 0})
    v1_cands: list[dict[str, Any]] = []
    for c in candidates:
        pct = float(c.get("gap", 0.0))
        lim = float(c.get("limit_pct", 10.0))
        if not (float(a_cfg.get("v1_gap_min", -4.0)) <= pct < float(a_cfg.get("v1_gap_max", 3.0))):
            continue
        if pct >= lim - 0.5:
            continue
        lb = int(c.get("lb", 0))
        h = int(c.get("board_yz", 0))
        s = w["lb"] * lb + w["gap"] * pct + w["heat"] * h + (w["high"] if lb >= 5 else 0)
        tier = 0 if c.get("board", "") in dir_boards[:2] else (1 if lb > 0 or h > 0 else 2)
        v1_cands.append({**c, "v1Score": round(s, 2), "tier": tier})

    v1_cands.sort(key=lambda x: (x["tier"], -x["v1Score"]))
    return {
        "picks": picks,
        "picksV1": v1_cands[:5],
        "decomp": {
            "candN": len(candidates),
            "picksN": len(picks),
            "top20": (scored + vetoed)[:20],
        },
        "vetoed": vetoed,
    }
