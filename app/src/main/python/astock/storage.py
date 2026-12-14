"""Cross-platform & Android writable storage / timezone resolver."""
from __future__ import annotations

import os
import shutil
from datetime import timedelta, timezone, tzinfo
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None  # type: ignore


def get_tz() -> tzinfo:
    """Return Asia/Shanghai tzinfo, falling back to fixed UTC+8 on minimal Android ROMs."""
    if ZoneInfo is not None:
        try:
            return ZoneInfo("Asia/Shanghai")
        except Exception:
            pass
    return timezone(timedelta(hours=8), name="Asia/Shanghai")


def bundle_root() -> Path:
    return Path(__file__).resolve().parent.parent


def resolve_data_root(root: Path | str | None = None) -> Path:
    if root is not None:
        return Path(root).resolve()
    env_dir = os.environ.get("ASTOCK_DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir).resolve()
    return bundle_root()


def bootstrap_data_dir(data_root: Path | str | None = None, src_root: Path | None = None) -> Path:
    d_root = resolve_data_root(data_root)
    b_root = Path(src_root).resolve() if src_root else bundle_root()

    for sub in ("astock/config", "hot", "records"):
        (d_root / sub).mkdir(parents=True, exist_ok=True)

    for rel in (
        "astock/config/strategy.json",
        "astock/config/feeds.json",
        "hot/holidays.json",
        "hot/changelog.json",
    ):
        dst = d_root / rel
        src = b_root / rel
        if not dst.exists() and src.exists() and dst != src:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
    return d_root
