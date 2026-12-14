"""Self-check suite: doctor, strategy-check, freshness, health."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

from .config import CONFIG_PATH, load_strategy
from .storage import bundle_root, get_tz, resolve_data_root

TZ = get_tz()


def load_holidays(root: Path | None = None) -> set[str]:
    d_root = resolve_data_root(root)
    for base in (d_root, bundle_root()):
        hol_file = base / "hot/holidays.json"
        if hol_file.exists():
            try:
                return set(json.loads(hol_file.read_text(encoding="utf-8")))
            except Exception:
                pass
    return set()


def last_trading_day(now: datetime | None = None, holidays: set[str] | None = None) -> str:
    dt = now or datetime.now(TZ)
    hol = holidays if holidays is not None else load_holidays()
    if dt.weekday() < 5 and dt.strftime("%H:%M") < "09:15":
        dt = dt - timedelta(days=1)
    while dt.weekday() >= 5 or dt.strftime("%Y-%m-%d") in hol:
        dt = dt - timedelta(days=1)
    return dt.strftime("%Y-%m-%d")


def run_doctor(root: Path | None = None) -> tuple[bool, list[str]]:
    d_root = resolve_data_root(root)
    msgs: list[str] = []
    ok = True
    try:
        p = d_root / "astock/config/strategy.json"
        cfg = load_strategy(p if p.exists() else CONFIG_PATH)
        required_keys = ["emo_v3", "stock_stage", "top10", "daban", "promote", "auction", "paper"]
        missing = [k for k in required_keys if k not in cfg]
        if missing:
            ok = False
            msgs.append(f"❌ strategy.json 缺少字段: {missing}")
        else:
            msgs.append(f"✅ strategy.json 单源完整 (version={cfg.get('version')}, capital={cfg['paper']['capital']})")
    except Exception as exc:
        ok = False
        msgs.append(f"❌ strategy.json 解析失败: {exc}")
    return ok, msgs


def run_strategy_check(root: Path | None = None) -> tuple[bool, list[str]]:
    d_root = resolve_data_root(root)
    p = d_root / "astock/config/strategy.json"
    cfg = load_strategy(p if p.exists() else CONFIG_PATH)
    msgs: list[str] = []
    ok = True
    if cfg.get("daban", {}).get("verdict_priority", True):
        ok = False
        msgs.append("❌ daban.verdict_priority 应为 false（已证伪超预期优先）")
    else:
        msgs.append("✅ daban.verdict_priority=false")
    if cfg.get("first_board", {}).get("enabled_in_sort", True):
        ok = False
        msgs.append("❌ first_board.enabled_in_sort 应为 false（12月失效，仅影子跑）")
    else:
        msgs.append("✅ first_board 仅影子运行")
    msgs.append(f"✅ 规则冻结期至 {cfg.get('frozen_until', '未设置')}")
    return ok, msgs


def run_freshness(root: Path | None = None, now: datetime | None = None) -> tuple[bool, list[str]]:
    d_root = resolve_data_root(root)
    dt = now or datetime.now(TZ)
    holidays = load_holidays(d_root)
    expected = last_trading_day(dt, holidays)
    msgs: list[str] = []
    ok = True
    for rel in ("hot/close.json", "hot/daban926.json", "hot/plan926.json"):
        p = d_root / rel
        if not p.exists():
            msgs.append(f"⚠ {rel} 不存在（尚未生成）")
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            d = data.get("date", "")
            if d != expected:
                ok = False
                msgs.append(f"❌ {rel} 日期 {d or '空'} != 期望交易日 {expected}")
            else:
                msgs.append(f"✅ {rel} 日期一致 ({d})")
        except Exception as exc:
            ok = False
            msgs.append(f"❌ {rel} 读取失败: {exc}")
    return ok, msgs


def run_health(root: Path | None = None, now: datetime | None = None) -> tuple[bool, list[str]]:
    d_root = resolve_data_root(root)
    ok_d, m_d = run_doctor(d_root)
    ok_s, m_s = run_strategy_check(d_root)
    ok_f, m_f = run_freshness(d_root, now)
    guard_file = d_root / "records/guard_status.json"
    ok_g = True
    m_g: list[str] = []
    if guard_file.exists():
        try:
            g = json.loads(guard_file.read_text(encoding="utf-8"))
            if not g.get("ok", True):
                ok_g = False
                m_g.append(f"❌ 守卫失败: {'; '.join(g.get('problems', []))}")
            else:
                m_g.append(f"✅ 守卫通过 ({g.get('date', '')})")
        except Exception as exc:
            ok_g = False
            m_g.append(f"❌ 守卫文件损坏: {exc}")
    else:
        m_g.append("⚠ 尚无守卫记录 records/guard_status.json")

    all_ok = ok_d and ok_s and ok_f and ok_g
    return all_ok, m_d + m_s + m_f + m_g
