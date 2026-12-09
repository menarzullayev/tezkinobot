"""Streaming bridge id: tezkino_id == MediaContent.custom_code (ADR-012 A1).

Format: ``{prefix}{numeric_id}`` where numeric_id is the AsilMedia catalog key.

Renamed from ``am-`` → ``as-`` (2026-08): ``am`` reads as vulgar in Uzbek; ``as`` = AsilMedia / asil.
"""

from __future__ import annotations

BRIDGE_ID_PREFIX = "as-"
LEGACY_BRIDGE_ID_PREFIX = "am-"


def format_bridge_id(numeric_id: int | str) -> str:
    return f"{BRIDGE_ID_PREFIX}{numeric_id}"


def parse_bridge_numeric_id(code: str | None) -> int | None:
    """Extract AsilMedia numeric id from a bridge slug (current or legacy prefix)."""
    if not code:
        return None
    for prefix in (BRIDGE_ID_PREFIX, LEGACY_BRIDGE_ID_PREFIX):
        if code.startswith(prefix):
            tail = code[len(prefix) :]
            if tail.isdigit():
                return int(tail)
            return None
    return None


def is_bridge_id(code: str | None) -> bool:
    return parse_bridge_numeric_id(code) is not None


def normalize_bridge_id(code: str | None) -> str | None:
    """Map legacy ``am-*`` to canonical ``as-*``; pass through other strings unchanged."""
    num = parse_bridge_numeric_id(code)
    if num is None:
        return code
    return format_bridge_id(num)
