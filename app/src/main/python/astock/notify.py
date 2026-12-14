"""Mobile (Android native / Termux / Bark) & webhook notification dispatcher with deduplication."""
from __future__ import annotations

import json
import subprocess
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from .storage import get_tz, resolve_data_root

TZ = get_tz()
_ANDROID_NOTIFIER: Callable[[str, str], bool] | None = None


def register_android_notifier(fn: Callable[[str, str], bool] | None) -> None:
    global _ANDROID_NOTIFIER
    _ANDROID_NOTIFIER = fn


def _load_feeds_cfg(root: Path) -> dict[str, Any]:
    p = root / "astock/config/feeds.json"
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def send_notify(root: Path | None, title: str, body: str, slot: str = "manual") -> bool:
    d_root = resolve_data_root(root)
    dt = datetime.now(TZ)
    ymd = dt.strftime("%Y%m%d")
    hot = d_root / "hot"
    rec = d_root / "records"
    hot.mkdir(parents=True, exist_ok=True)
    rec.mkdir(parents=True, exist_ok=True)

    dedup = hot / f".pushed_{slot}_{ymd}"
    if slot != "manual" and dedup.exists():
        return False

    cfg = _load_feeds_cfg(d_root).get("notify", {})
    ntype = cfg.get("type", "android")
    ok = False

    if ntype == "android":
        if _ANDROID_NOTIFIER is not None:
            try:
                ok = bool(_ANDROID_NOTIFIER(title, body))
            except Exception:
                ok = False
        else:
            try:
                res = subprocess.run(["termux-notification", "--title", title, "--content", body], check=False)
                ok = res.returncode == 0
            except FileNotFoundError:
                ok = False
    elif ntype == "termux":
        try:
            res = subprocess.run(["termux-notification", "--title", title, "--content", body], check=False)
            ok = res.returncode == 0
        except FileNotFoundError:
            ok = False
    elif ntype == "bark" and cfg.get("bark_key"):
        url = f"https://api.day.app/{cfg['bark_key']}/{urllib.parse.quote(title)}/{urllib.parse.quote(body)}"
        try:
            with urllib.request.urlopen(url, timeout=8) as r:
                ok = r.status == 200
        except Exception:
            ok = False
    elif ntype in ("feishu", "wecom", "webhook") and cfg.get("webhook_url"):
        payload = {"msg_type": "text", "content": {"text": f"{title}\n{body}"}}
        req = urllib.request.Request(
            cfg["webhook_url"],
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                ok = 200 <= r.status < 300
        except Exception:
            ok = False

    with (rec / "notify_log.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": dt.isoformat(), "slot": slot, "type": ntype, "title": title, "body": body, "ok": ok}, ensure_ascii=False) + "\n")
    if slot != "manual":
        dedup.write_text(dt.isoformat(), encoding="utf-8")
    return ok
