"""Configuration loader for the single source of truth strategy.json."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

CONFIG_PATH = Path(__file__).resolve().parent / "strategy.json"


def load_strategy(path: Path | None = None) -> dict[str, Any]:
    if path is not None and Path(path).exists():
        target = Path(path)
    else:
        env_dir = os.environ.get("ASTOCK_DATA_DIR", "").strip()
        candidate = Path(env_dir) / "astock/config/strategy.json" if env_dir else None
        target = candidate if (candidate and candidate.exists()) else CONFIG_PATH
    with target.open("r", encoding="utf-8") as f:
        return json.load(f)
