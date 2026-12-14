"""Streamlined Daban (limit-up sealing) decision chain."""
from __future__ import annotations

from typing import Any

from .chip import score_chip
from .core import classify_core
from .emo import daban_mode
from .expect926 import judge_expectation
from .promote import score_promote
from .stock_stage import classify_stock_stage


def _board_has_inflow(board: str, board_cycles: dict[str, dict[str, Any]]) -> bool:
    info = board_cycles.get(board, {})
    if info.get("stage") in ("发酵", "高潮"):
        return True
    if float(info.get("em", 0.0)) > 0 and int(info.get("up_streak", 0)) >= 2:
        return True
    return False


def _buyability_rank(item: dict[str, Any]) -> int:
    # 可买性优先排序：符合预期(0) > 首板超预期(1) > 连板超预期(2)
    v = item.get("verdict", "")
    lb = int(item.get("lb", 0))
    if v == "符合预期":
        return 0
    if v == "超预期":
        return 2 if lb >= 2 else 1
    return 3


def evaluate_daban_candidates(
    candidates: list[dict[str, Any]],
    emo_ctx: dict[str, Any],
    board_cycles: dict[str, dict[str, Any]],
    cfg: dict[str, Any],
) -> dict[str, Any]:
    """
    精简打板主干判定链：
    1. 情绪档硬约束（弱/中/强 + 乌江望月降级）
    2. 一字/准一字隔离入 core_watch，绝不进可买动作区
    3. 预期表 -> 板块/筹码准入 -> 个股阶段过滤（退潮/冰点放弃，分歧降观察）
    4. 过热日（昨涨停>=100）二板票降观察
    5. 排序：核心 -> 晋级分（daban.verdict_priority=false）；展示层按可买性置顶
    """
    d_cfg = cfg.get("daban", {})
    emo_stage = emo_ctx.get("stage", "分歧")
    zt_count = int(emo_ctx.get("zt_count", 0))
    prev_zt_count = int(emo_ctx.get("prev_zt_count", zt_count))
    max_board = int(emo_ctx.get("max_board", 1))
    prev_seal_rate = float(emo_ctx.get("prev_seal_rate", 100.0))
    prev_fried = int(emo_ctx.get("prev_fried_count", 0))

    mode, mode_reasons = daban_mode(
        emo_stage, zt_count, max_board, prev_seal_rate, prev_fried, cfg
    )

    rows: list[dict[str, Any]] = []
    watch_only: list[dict[str, Any]] = []
    core_watch: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    for c in candidates:
        code = c["code"]
        name = c["name"]
        lb = int(c.get("lb", 1))
        gap = float(c.get("gap", 0.0))
        lim = float(c.get("limit_pct", 10.0))
        board = c.get("board", "")
        open_type = c.get("open_type", "换手")

        is_yizi = gap >= (lim - 0.5) or open_type in ("一字", "准一字", "T字")
        stock_stage, _ = classify_stock_stage(
            lb=lb,
            open_count=int(c.get("open_count", 0)),
            is_broken_yesterday=bool(c.get("is_broken_yesterday", False)),
            prev_pct=float(c.get("prev_pct", 0.0)),
            vol_ratio=float(c.get("vol_ratio", 1.0)),
            cfg=cfg,
        )
        core_tier = classify_core(
            lb=lb,
            market_max_lb=max_board,
            board_rank=int(c.get("board_rank", 99)),
            open_count=int(c.get("open_count", 0)),
        )
        exp = judge_expectation(
            gap=gap,
            lb=lb,
            is_sec_seal=bool(c.get("is_sec_seal", False)),
            seal_amt_yi=float(c.get("seal_amt_yi", 0.0)),
        )
        chip_score, chip_note = score_chip(
            vol_spikes_30d=int(c.get("vol_spikes_30d", 0)),
            board_vol_ratio=float(c.get("board_vol_ratio", 1.2)),
            has_unlock_90d=bool(c.get("has_unlock_90d", False)),
            holder_chg_pct=float(c.get("holder_chg_pct", 0.0)),
            is_st=bool(c.get("is_st", False)),
        )
        board_inflow = _board_has_inflow(board, board_cycles)
        chip_ok = chip_score >= (
            int(d_cfg.get("chip_min_streak", 4))
            if lb >= 2
            else int(d_cfg.get("chip_min_first", 3))
        )
        promote_pts, promote_tag, promote_why = score_promote(
            lb=lb,
            seal_time=c.get("prev_seal_time", "10:00"),
            open_count=int(c.get("open_count", 0)),
            core_tier=core_tier,
            board_inflow=board_inflow,
            is_sector_leader=int(c.get("board_rank", 99)) == 1,
            cfg=cfg,
        )

        item = {
            "code": code,
            "name": name,
            "lb": lb,
            "gap": round(gap, 2),
            "board": board,
            "open_type": "一字" if is_yizi else open_type,
            "stock_stage": stock_stage,
            "core": core_tier,
            "tier": exp.tier,
            "verdict": exp.verdict,
            "prob": exp.prob,
            "fillable_rate": exp.fillable_rate,
            "buyable_label": exp.buyable_label,
            "chip": chip_score,
            "chip_note": chip_note,
            "board_inflow": board_inflow,
            "promote": promote_pts,
            "promote_tag": promote_tag,
            "promote_why": promote_why,
        }

        if is_yizi:
            item["action"] = "一字核心"
            core_watch.append(item)
            continue

        if stock_stage in ("退潮", "冰点"):
            item["action"] = "放弃"
            item["reason"] = f"个股阶段={stock_stage}"
            rejected.append(item)
            continue

        if exp.verdict == "不及预期":
            item["action"] = "放弃"
            item["reason"] = "竞价不及预期"
            rejected.append(item)
            continue

        # 情绪弱档硬约束：只留市场最高板
        if mode == "弱" and lb < max_board:
            item["action"] = "放弃"
            item["reason"] = "弱档只留最高板"
            rejected.append(item)
            continue

        # 板块/筹码准入
        if exp.verdict == "超预期":
            passed_gate = board_inflow or chip_ok
        else:
            passed_gate = board_inflow and chip_ok

        if not passed_gate:
            item["action"] = "观察"
            item["reason"] = "板块/筹码未达标"
            watch_only.append(item)
            continue

        if mode == "中" and not board_inflow:
            item["action"] = "观察"
            item["reason"] = "中档情绪要求板块流入"
            watch_only.append(item)
            continue

        if stock_stage == "分歧":
            item["action"] = "观察"
            item["reason"] = "个股分歧降观察"
            watch_only.append(item)
            continue

        if prev_zt_count >= int(d_cfg.get("overheat_zt_count", 100)) and lb == 2:
            item["action"] = "观察"
            item["reason"] = f"过热日(昨涨停{prev_zt_count})二板降观察"
            watch_only.append(item)
            continue

        item["action"] = "打"
        rows.append(item)

    core_rank = {"核心": 0, "跟风": 1, "普通": 2}
    rows.sort(
        key=lambda x: (
            _buyability_rank(x),
            core_rank.get(x["core"], 2),
            -x["promote"],
            -x["prob"],
        )
    )

    return {
        "mode": mode,
        "mode_reasons": mode_reasons,
        "rows": rows,
        "watch_only": watch_only,
        "core_watch": core_watch,
        "rejected": rejected,
        "empty_reason": "弱档最高板一字或无可打标的，今日空仓" if not rows else "",
    }
