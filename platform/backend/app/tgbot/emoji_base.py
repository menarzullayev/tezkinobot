"""Prioritized custom-emoji base — resolve a glyph to a branded custom-emoji document id.

The bot renders branded (premium) ✅/❌ etc. as ``<tg-emoji>`` custom emoji when the bot owner has a Telegram
Premium subscription (Bot API 9.4). Which id to use for a glyph is a PO decision (2026-07-19): prefer the
``TgAndroidIcons`` pack, fall back to ``tgmacicons``, then ``RestrictedEmoji`` — and it must be trivial to add
more packs later. This module owns that resolution; the data (priority order + per-pack glyph→id maps) lives in
``emoji_base.json`` next to it, so adding a pack is a pure data edit (no code change).

``resolve_emoji_id(glyph)`` walks the priority list and returns the id from the FIRST pack that has the glyph,
or ``None`` when no configured pack carries it (caller then renders the plain glyph). Everything is lru-cached —
the JSON is read once. All shipped ids were verified live via ``get_custom_emoji_stickers`` (they are the real,
animated ✅/❌ from those three packs); a bad/removed id degrades gracefully because Telegram shows the plain
fallback glyph that ``<tg-emoji>`` always carries.
"""

import functools
import json
import logging
from pathlib import Path

logger = logging.getLogger("tezkino.tgbot.emoji")

_BASE_PATH = Path(__file__).parent / "emoji_base.json"


@functools.lru_cache(maxsize=1)
def _load() -> tuple[tuple[str, ...], dict[str, dict[str, str]]]:
    """Load (priority, packs) from ``emoji_base.json`` once. On any error, degrade to empty (→ plain glyphs)."""
    try:
        data = json.loads(_BASE_PATH.read_text(encoding="utf-8"))
        priority = tuple(data.get("priority", []))
        packs = data.get("packs", {})
        return priority, packs
    except Exception:  # noqa: BLE001 — a malformed base must never break message rendering; fall back to plain
        logger.warning("emoji base failed to load (%s) — falling back to plain glyphs", _BASE_PATH, exc_info=True)
        return (), {}


def resolve_emoji_id(glyph: str) -> str | None:
    """Return the branded custom-emoji document id for ``glyph`` from the highest-priority pack that has it.

    Walks the ``priority`` order and returns the first pack's id for ``glyph``; ``None`` if no pack carries it
    (the caller renders the plain ``glyph``). ASCII-digit validation happens downstream in ``custom_emoji``.
    """
    priority, packs = _load()
    for pack in priority:
        eid = packs.get(pack, {}).get(glyph)
        if eid:
            return eid
    return None
