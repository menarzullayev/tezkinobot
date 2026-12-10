"""Lightweight v1 comment moderation — length, flood, and a small blocklist."""

from __future__ import annotations

import re

MAX_BODY = 800
MIN_BODY = 2

_BLOCKLIST = re.compile(
    r"viagra|casino\s*bonus|crypto\s*giveaway|t\.me/\+|bit\.ly/|xxx|porn|onlyfans",
    re.IGNORECASE,
)
_URL_FLOOD = re.compile(r"https?://", re.IGNORECASE)
_REPEAT_CHAR = re.compile(r"(.)\1{8,}")


def normalize_comment_body(raw: str) -> str:
    return " ".join((raw or "").strip().split())


def validate_comment_body(body: str) -> str | None:
    """Return an error code, or None if OK."""
    text = normalize_comment_body(body)
    if len(text) < MIN_BODY:
        return "too_short"
    if len(text) > MAX_BODY:
        return "too_long"
    if _BLOCKLIST.search(text):
        return "blocked"
    if _REPEAT_CHAR.search(text):
        return "blocked"
    if len(_URL_FLOOD.findall(text)) >= 3:
        return "blocked"
    return None
