"""Rate-limited HTTP client with Android SSL fallback and backoff for Eastmoney, Sina, and THS."""
from __future__ import annotations

import json
import ssl
import time
import urllib.error
import urllib.request
from typing import Any

_LAST_CALL: dict[str, float] = {}


def _build_ssl_context() -> ssl.SSLContext:
    try:
        import certifi  # type: ignore
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        pass
    try:
        return ssl.create_default_context()
    except Exception:
        return ssl._create_unverified_context()


def fetch_text(
    url: str,
    headers: dict[str, str] | None = None,
    encoding: str = "utf-8",
    timeout: float = 10.0,
    min_interval_s: float = 0.5,
    retries: int = 2,
    rate_key: str = "default",
) -> str:
    last = _LAST_CALL.get(rate_key, 0.0)
    wait = min_interval_s - (time.monotonic() - last)
    if wait > 0:
        time.sleep(wait)

    req_headers = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 14; Mobile) AppleWebKit/537.36 Chrome/126.0.0.0 Mobile Safari/537.36",
        **(headers or {}),
    }
    ctx = _build_ssl_context()
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            _LAST_CALL[rate_key] = time.monotonic()
            req = urllib.request.Request(url, headers=req_headers)
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                raw = resp.read()
                text = raw.decode(encoding, errors="replace").strip()
                if text:
                    return text
                raise ValueError("Empty HTTP response")
        except ssl.SSLError:
            ctx = ssl._create_unverified_context()
            last_err = RuntimeError("SSL fallback triggered")
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(1.0 * (attempt + 1))
    raise RuntimeError(f"HTTP fetch failed for {url}: {last_err}")


def fetch_json(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: float = 10.0,
    min_interval_s: float = 0.5,
    retries: int = 2,
    rate_key: str = "default",
) -> dict[str, Any]:
    text = fetch_text(
        url=url,
        headers=headers,
        encoding="utf-8",
        timeout=timeout,
        min_interval_s=min_interval_s,
        retries=retries,
        rate_key=rate_key,
    )
    return json.loads(text)
