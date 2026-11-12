"""Parse and pick Telegram storage message ids per quality (ADR-027)."""

from __future__ import annotations

import json
import re

_CANONICAL = ("480p", "720p", "1080p")
_LABEL_RE = re.compile(r"^(\d{3,4})p$")


def normalize_quality_label(raw: str) -> str | None:
    """Map ``480p``, ``720p-2``, etc. to canonical ``480p`` / ``720p`` / ``1080p``."""
    if not raw:
        return None
    text = raw.strip().lower()
    if text in _CANONICAL:
        return text
    m = _LABEL_RE.match(text.split("-", 1)[0])
    if not m:
        return None
    label = f"{m.group(1)}p"
    return label if label in _CANONICAL else None


def normalize_telegram_variants(raw: dict[str, int] | None) -> dict[str, int]:
    """Return canonical quality → message_id map."""
    if not raw:
        return {}
    out: dict[str, int] = {}
    for key, val in raw.items():
        q = normalize_quality_label(str(key))
        if not q:
            continue
        try:
            mid = int(val)
        except (TypeError, ValueError):
            continue
        if mid > 0:
            out[q] = mid
    return out


def dump_telegram_variants(variants: dict[str, int]) -> str:
    return json.dumps(variants, separators=(",", ":"), sort_keys=True)


def parse_telegram_variants(raw: str | None) -> dict[str, int]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    if not isinstance(parsed, dict):
        return {}
    return normalize_telegram_variants({str(k): int(v) for k, v in parsed.items() if v is not None})


def pick_telegram_message_id(
    entry: object,
    *,
    quality: str | None = None,
    default_quality: str = "720p",
) -> int | None:
    """Resolve storage message id from telegram_variants or legacy channel_message_id."""
    variants = parse_telegram_variants(getattr(entry, "telegram_variants", None))
    q = normalize_quality_label(quality or "") if quality else None
    if q and q in variants:
        return variants[q]
    if default_quality in variants:
        return variants[default_quality]
    if variants:
        for pref in (default_quality, "720p", "1080p", "480p"):
            if pref in variants:
                return variants[pref]
        return next(iter(variants.values()))
    mid = getattr(entry, "channel_message_id", None)
    return int(mid) if mid else None


def list_telegram_qualities(entry: object) -> list[str]:
    variants = parse_telegram_variants(getattr(entry, "telegram_variants", None))
    if variants:
        order = {"1080p": 0, "720p": 1, "480p": 2}
        return sorted(variants.keys(), key=lambda q: (order.get(q, 9), q))
    if getattr(entry, "channel_message_id", None):
        return ["720p"]
    return []
