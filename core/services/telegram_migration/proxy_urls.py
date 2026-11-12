"""Filter dead proxy CDN URLs (mirror of platform dead_proxy_hosts)."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlparse

from core.services.telegram_migration.constants import CANONICAL_QUALITIES, DEAD_PROXY_HOSTS


def hostname_of(url: str) -> str | None:
    if not isinstance(url, str) or not url.strip():
        return None
    try:
        host = urlparse(url.strip()).hostname
    except ValueError:
        return None
    return host.lower() if host else None


def is_dead_proxy_url(url: Any) -> bool:
    if not isinstance(url, str):
        return False
    host = hostname_of(url)
    return bool(host) and host in DEAD_PROXY_HOSTS


def normalize_quality_label(raw: str) -> str | None:
    if not raw:
        return None
    base = raw.strip().lower().split("-", 1)[0]
    return base if base in CANONICAL_QUALITIES else None


def pick_proxy_variants(stream_variants_json: str | None) -> dict[str, str]:
    """Map canonical 480p/720p/1080p → first live proxy URL."""
    if not stream_variants_json:
        return {}
    try:
        parsed = json.loads(stream_variants_json)
    except (TypeError, ValueError):
        return {}
    if not isinstance(parsed, dict):
        return {}
    out: dict[str, str] = {}
    for key, url in parsed.items():
        if not isinstance(url, str) or not url.strip() or is_dead_proxy_url(url):
            continue
        q = normalize_quality_label(str(key))
        if q and q not in out:
            out[q] = url.strip()
    return out
