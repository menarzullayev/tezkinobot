"""Overview section (id="overview") — the console's default deep-dive: capabilities · health · raw API flags.

Holds the DETAIL that the old flat /getme panel showed inline (the dashboard now shows only the rolled-up verdict).
Read-only (no actions → no router): the friendly localized capability lines, the friendly menu-button label + the
count, the extended health block (webhook · Stars · DB), and the collapsed technical blockquote of the RAW Bot-API
flag names. It re-uses the shared ``signals`` from the shell's ONE gather — it never re-fetches.
"""

from __future__ import annotations

from typing import Any

from app.config import get_settings
from app.presentation.bot.emoji_base import resolve_emoji_id
from app.presentation.bot.i18n import t
from app.presentation.bot.markup import custom_emoji
from .base import PanelContext, Section, register

settings = get_settings()


# The five getMe capability flags, in a stable display order, paired with the i18n key of their friendly line.
# The RAW Bot-API field name (used verbatim in the collapsed technical blockquote) is the tuple's first element;
# the human-readable line is ``t(key)``.
_CAP_FLAGS: tuple[tuple[str, str], ...] = (
    ("can_join_groups", "getme.cap.join_groups"),
    ("can_read_all_group_messages", "getme.cap.read_all"),
    ("supports_inline_queries", "getme.cap.inline"),
    ("can_connect_to_business", "getme.cap.business"),
    ("has_main_web_app", "getme.cap.web_app"),
)

# Friendly localized labels for the menu-button type in the PRIMARY view. The RAW Bot-API token
# (``web_app`` / ``commands`` / ``default``) is mapped to a human string via i18n; an UNKNOWN token falls back to
# the raw token itself (never blank).
_MENU_TYPE_LABEL_KEYS: dict[str, str] = {
    "web_app": "getme.menu.type.web_app",
    "commands": "getme.menu.type.commands",
    "default": "getme.menu.type.default",
}


def _flag_mark(ok: bool) -> str:
    """Render a ✅/❌ flag as a branded (premium) custom emoji when available, else plain.

    The glyph is resolved through the prioritized emoji base (:func:`resolve_emoji_id`) and
    :func:`app.presentation.bot.markup.custom_emoji` emits the ``⟦emoji:<id>:glyph⟧`` sentinel the send path rewrites to a
    ``<tg-emoji>``. The plain glyph is the mandatory Telegram fallback (non-premium viewers / lapsed Premium), so it
    degrades gracefully. ``BOT_USE_CUSTOM_EMOJI=false`` (or no pack carrying the glyph) ⇒ plain ✅/❌.
    """
    glyph = "✅" if ok else "❌"
    if not settings.bot_use_custom_emoji:
        return glyph
    emoji_id = resolve_emoji_id(glyph)
    if not emoji_id:
        return glyph
    return custom_emoji(emoji_id, glyph)


def _menu_type(signals: Any) -> str:
    """The menu-button type as its clean Bot-API string (``.value`` of the ``MenuButtonType`` StrEnum)."""
    raw = getattr(signals["menu"], "type", "?")
    return getattr(raw, "value", raw)


def _menu_label(signals: Any) -> str:
    """The friendly localized menu-button label; an unknown (future) token falls back to the raw token, never blank."""
    raw = _menu_type(signals)
    key = _MENU_TYPE_LABEL_KEYS.get(raw)
    return t(key) if key else raw


def _capabilities_block(me: Any) -> list[str]:
    """Friendly localized capability lines. ``has_main_web_app`` (always ❌, unfixable from the panel — a BotFather
    global) gets a dim hint pointing the admin to BotFather so it is not an unexplained dead-end red ❌."""
    lines = [t("getme.capabilities")]
    for flag, key in _CAP_FLAGS:
        ok = bool(getattr(me, flag, False))
        line = f"{_flag_mark(ok)} {t(key)}"
        if flag == "has_main_web_app" and not ok:
            line += t("getme.cap.web_app_hint")
        lines.append(line)
    return lines


def _health_block(signals: Any) -> list[str]:
    """Extended health: webhook · Stars balance · DB — each a compact localized line."""
    webhook = signals["webhook"]
    if webhook is None:
        webhook_line = t("getme.health.webhook_unknown")
    elif getattr(webhook, "url", ""):
        webhook_line = t("getme.health.webhook_set", pending=getattr(webhook, "pending_update_count", 0))
    else:
        # No webhook url ⇒ the bot is on long-polling (getUpdates), which is exactly the hybrid design.
        webhook_line = t("getme.health.webhook_polling")

    stars = signals["stars"]
    stars_line = t("getme.health.stars", amount=stars) if stars is not None else t("getme.health.stars_unavailable")
    db_line = t("getme.health.db_ok") if signals["db_ok"] else t("getme.health.db_error")
    return [t("getme.health.title"), webhook_line, stars_line, db_line]


def _raw_flags_blockquote(signals: Any) -> list[str]:
    """The RAW Bot-API flag names (technical view) as ``>>> `` marker lines → one collapsed expandable blockquote.

    ``md_to_html`` wraps a contiguous ``>>> `` run in a single balanced ``<blockquote expandable>``. The flag names
    are literal Bot-API identifiers (trusted, no interpolation) in ``code``. The RAW menu-button token is surfaced
    here too so nothing is lost when the primary view shows the friendly localized label.
    """
    lines = [f">>> {t('getme.raw.title')}"]
    for flag, _key in _CAP_FLAGS:
        mark = "✅" if bool(getattr(signals["me"], flag, False)) else "❌"
        lines.append(f">>> {mark} `{flag}`")
    lines.append(f">>> {t('getme.raw.menu_button', raw=_menu_type(signals))}")
    return lines


async def render(ctx: PanelContext) -> str:
    """Overview body: capabilities · command count + menu label · health block · raw-flags blockquote.

    Author markup-dialect (``**bold**`` / `` `code` `` / ``>>> `` blockquote / emoji glyphs); the send boundary
    brands emoji + converts markup. Everything reads from the shared ``ctx.signals`` — no live fetch here.
    """
    signals = ctx.signals
    me = signals["me"]
    blocks: list[list[str]] = [
        _capabilities_block(me),
        [
            t("getme.commands", count=len(signals["commands"])),
            t("getme.menu_button", menu=_menu_label(signals)),
        ],
        _health_block(signals),
        _raw_flags_blockquote(signals),
    ]
    return "\n\n".join("\n".join(block) for block in blocks)


SECTION = register(Section(id="overview", icon="🗂", title_key="getme.sec.overview.title", order=10, render=render))
