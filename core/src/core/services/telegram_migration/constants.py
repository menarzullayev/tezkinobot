"""Shared constants for telegram migration pipeline."""

from __future__ import annotations

CANONICAL_QUALITIES = ("480p", "720p", "1080p")
DEFAULT_QUALITY = "720p"
# Prefer 720p for default stream; fall back when CDN lacks that rung.
DEFAULT_QUALITY_FALLBACK = ("720p", "1080p", "480p")


def pick_default_quality(variants: dict[str, int]) -> str | None:
    """Choose register/play default from uploaded telegram variant message ids."""
    for q in DEFAULT_QUALITY_FALLBACK:
        if q in variants:
            return q
    return next(iter(variants), None)


MAX_TELEGRAM_BYTES = 4 * 1024 * 1024 * 1024  # 4 GiB Premium bot upload limit
DEFAULT_STATE_PATH = "data/migration/telegram/state.jsonl"
DEFAULT_WORK_ROOT = "data/migration/telegram/work"

# Keep in sync with platform/backend/app/infrastructure/dead_proxy_hosts.py
DEAD_PROXY_HOSTS = frozenset(
    {
        "mobi.mytube.uz",
        "cache.mytube.uz",
        "d3.kinohit.uz",
        "ftp5.netco.uz",
        "vikingfile.com",
        "www.vikingfile.com",
        "tasix.me",
        "www.tasix.me",
    }
)
