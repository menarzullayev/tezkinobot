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

# U+FE0F VARIATION SELECTOR-16 — the "render as emoji" selector. The same glyph appears in the base with or
# without it depending on the pack's source (⭐ vs ⭐️, ⚠ vs ⚠️, 🖼 vs 🖼️), and outgoing text may carry either
# form. :func:`resolve_emoji_id` tries the exact glyph, then its VS16-toggled twin, so a message glyph resolves
# to the branded id regardless of which VS16 form the base happens to store.
_VS16 = "️"


def _toggle_vs16(glyph: str) -> str | None:
    """Return ``glyph`` with its trailing VS16 added if absent / removed if present, or ``None`` when neither helps.

    A single-scalar base emoji (⭐) and its emoji-presentation form (⭐️ = ⭐+U+FE0F) are the same emoji to a
    reader but distinct dict keys; toggling the trailing selector lets one form match the other. Only the *trailing*
    VS16 is toggled (keycaps like ``1️⃣`` carry VS16 mid-sequence before U+20E3 and must be left intact) — returns
    ``None`` when toggling would produce the same string (no trailing VS16 to strip and adding one is handled by
    the add branch), so callers can skip a redundant second lookup.
    """
    if glyph.endswith(_VS16):
        return glyph[: -len(_VS16)]  # strip a trailing selector: ⭐️ → ⭐
    return glyph + _VS16  # add one: ⭐ → ⭐️ (harmless if the base has neither; lookup just misses)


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


def _resolve_exact(glyph: str) -> str | None:
    """First-pack (priority order) id for the EXACT ``glyph`` key, or ``None`` — no VS16 toggling (internal)."""
    priority, packs = _load()
    for pack in priority:
        eid = packs.get(pack, {}).get(glyph)
        if eid:
            return eid
    return None


def resolve_emoji_id(glyph: str) -> str | None:
    """Return the branded custom-emoji document id for ``glyph`` from the highest-priority pack that has it.

    Walks the ``priority`` order and returns the first pack's id for ``glyph``; ``None`` if no pack carries it
    (the caller renders the plain ``glyph``). Resolution is VS16-tolerant: it tries the exact glyph first, then the
    glyph with its trailing U+FE0F toggled (⭐ ↔ ⭐️, ⚠ ↔ ⚠️, 🖼 ↔ 🖼️), so a message glyph resolves regardless of
    which presentation form the base stores. ASCII-digit validation happens downstream in ``custom_emoji``.
    """
    eid = _resolve_exact(glyph)
    if eid:
        return eid
    twin = _toggle_vs16(glyph)
    if twin is not None and twin != glyph:
        return _resolve_exact(twin)
    return None


@functools.lru_cache(maxsize=1)
def base_glyphs() -> tuple[str, ...]:
    """All base-glyph KEYS (+ their VS16 twins) across every pack, deduped, sorted LONGEST-FIRST (greedy alternation).

    The system-wide text converter (:func:`app.tgbot.markup.convert_emoji`) builds a single regex alternation of
    these keys so it can find emoji occurrences in outgoing text. Longest-first ordering makes the alternation
    greedy at the cluster level: a ZWJ family (👨‍👩‍👧, 7 scalars) or a VS16 pair (⚠️) wins over its shorter
    sub-glyphs (👨, ⚠), so a multi-codepoint emoji is matched and branded as ONE unit and never split.

    We ALSO add each glyph's VS16-toggled twin to the key set (⭐ alongside ⭐️, ⚠ alongside ⚠️): outgoing text may
    carry either presentation form, and the base only stores one. Emitting both forms means the alternation MATCHES
    whichever the message used, and :func:`resolve_emoji_id` (VS16-tolerant) then maps it back to the stored id. The
    twin is only added when it does not collide with an existing distinct key. Cached (derived from the cached base
    exactly once); empty when the base failed to load (→ no conversion)."""
    _priority, packs = _load()
    keys: set[str] = set()
    for pack in packs.values():
        keys.update(pack.keys())
    # Add VS16 twins so both presentation forms are matchable (resolve_emoji_id maps the twin back to the stored id).
    for glyph in list(keys):
        twin = _toggle_vs16(glyph)
        if twin:
            keys.add(twin)
    # Longest-first so the regex alternation prefers the widest cluster; a stable secondary sort (the glyph itself)
    # keeps the compiled pattern deterministic across runs.
    return tuple(sorted(keys, key=lambda g: (-len(g), g)))
