"""aiogram command layer — the sole Telegram update consumer (Bot API).

The bot is a **hybrid** (docs/superpowers/specs/2026-07-18-aiogram-hybrid-bot-design.md):

- **aiogram** (this package) owns ALL updates — funnel commands + File Manager commands/callbacks + file
  uploads. It is the single ``getUpdates`` consumer (a bot token allows exactly one).
- **pyrotgfork** (``app/infrastructure/telegram.py``) runs with ``no_updates=True`` — a called MTProto library only: 2GB file
  forward/delete to the storage channel, streaming/download, entitlement ``get_chat_member``.

``build_bot`` returns ``None`` when the bot token is absent, so the app boots without Telegram credentials
(tickets/admin/seed still work) — mirroring the ``_DisconnectedClient`` placeholder on the pyrotgfork side.
"""

import functools
import logging
import re
from typing import Any, TypeVar

from aiogram import Bot, Dispatcher
from aiogram.client.default import Default, DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.methods import TelegramMethod
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

from app.infrastructure.logging_aiogram import HandlerLogContext, UpdateLogContext
from app.config import get_settings
from .admin import build_admin_routers
from .discovery import router as discovery_router
from .emoji_base import base_glyphs, resolve_emoji_id
from .fallback import router as fallback_router
from app.modules.storage.presentation.filemanager import router as filemanager_router
from .film_delivery import router as film_delivery_router
from .funnel import router as funnel_router
from .gate_slot_health import router as gate_slot_health_router
from .gate_watch import router as gate_watch_router
from .markup import convert_emoji, md_to_html
from .middleware import LocaleMiddleware
from .payments import router as payments_router
from .usersettings import router as usersettings_router

settings = get_settings()
logger = logging.getLogger("tezkino.tgbot")

_T = TypeVar("_T")


def _wants_html_markup(parse_mode: Any) -> bool:
    """True when an outgoing method should have its text run through :func:`md_to_html`.

    Convert only when the caller left ``parse_mode`` at the bot's default (the ``Default`` sentinel, which
    resolves to HTML here) or asked for HTML explicitly. If a handler ever opts into a *different* mode or
    ``None``, its text is passed through untouched.
    """
    return isinstance(parse_mode, Default) or parse_mode == ParseMode.HTML


# ─────────────────────────────── system-wide BUTTON emoji → icon_custom_emoji_id ───────────────────────────────
#
# A button carries a plain ``text`` (it is NOT run through md_to_html — inline-button labels have no entity markup),
# so a leading emoji there stays a plain glyph. Bot API 9.x lets a button show a branded custom emoji ICON via
# ``icon_custom_emoji_id`` (requires the bot owner to have Premium, which they do). At the send boundary we detect a
# COVERED leading emoji on every button, move it to ``icon_custom_emoji_id`` and strip it (+ one trailing space) from
# the label — so the user sees the branded icon, not the plain glyph AND the icon. aiogram models are pydantic and
# immutable-ish, so we rebuild each button via ``model_copy(update=…)`` (preserves callback_data / url / web_app /
# copy_text / every other field untouched). An UNCOVERED leading emoji (or none) leaves the button unchanged.


@functools.lru_cache(maxsize=1)
def _leading_emoji_pattern() -> re.Pattern[str] | None:
    """A longest-first emoji alternation ANCHORED at string start (``^``), compiled once, or ``None`` on empty base.

    Mirrors :func:`app.presentation.bot.markup._emoji_pattern` but anchored so it only matches an emoji at the START of a button
    label (a mid-label emoji is left alone — button icons brand the leading glyph only). Longest-first keeps a
    multi-codepoint leading cluster (⚠️, 👨‍👩‍👧) intact."""
    glyphs = base_glyphs()
    if not glyphs:
        return None
    # Trailing skin-tone negative lookahead (parity with markup._emoji_pattern): a leading 👍🏽 the base can't fully
    # cover is left plain rather than branding a bare 👍 icon and leaving a dangling swatch in the label.
    return re.compile("^(?:" + "|".join(re.escape(g) for g in glyphs) + r")(?![\U0001F3FB-\U0001F3FF])")


def _brand_button[ButtonT: (InlineKeyboardButton, KeyboardButton)](button: ButtonT) -> ButtonT:
    """Return ``button`` with a covered leading emoji moved into ``icon_custom_emoji_id`` and stripped from ``text``.

    Detects a COVERED leading emoji (resolvable to a branded id, VS16-tolerant via ``resolve_emoji_id``); if present,
    rebuilds the button with ``icon_custom_emoji_id`` set and the emoji (+ one following space) removed from the
    label. Uncovered leading emoji (or no leading emoji) ⇒ the button is returned UNCHANGED. Every other field
    (callback_data / url / web_app / copy_text / …) is preserved because we ``model_copy`` the original."""
    pattern = _leading_emoji_pattern()
    if pattern is None:
        return button
    text = getattr(button, "text", None)
    if not isinstance(text, str) or not text:
        return button
    match = pattern.match(text)
    if match is None:
        return button
    glyph = match.group(0)
    emoji_id = resolve_emoji_id(glyph)
    if not emoji_id or not (emoji_id.isascii() and emoji_id.isdigit()):
        return button  # uncovered / unusable id — leave the plain-glyph label untouched, no icon
    remainder = text[match.end() :]
    remainder = remainder.removeprefix(" ")
    if not remainder:  # an emoji-ONLY label (no words) would become text="" → Telegram rejects (BUTTON_TEXT_INVALID);
        return button  # keep the plain glyph as the label rather than move it to the icon and blank the text.
    return button.model_copy(update={"text": remainder, "icon_custom_emoji_id": emoji_id})


def _brand_markup(markup: Any) -> Any:
    """Rebuild an inline / reply keyboard with each button's leading emoji moved to ``icon_custom_emoji_id``.

    Handles :class:`InlineKeyboardMarkup` (``inline_keyboard``) and :class:`ReplyKeyboardMarkup` (``keyboard``); any
    other markup type (``ForceReply`` / ``ReplyKeyboardRemove`` / ``None``) is returned untouched. Rebuilt immutably
    (new rows of new buttons) so the caller's markup object is never mutated in place. When NO button changed the
    ORIGINAL object is returned (identity-preserving), so the send-boundary ``branded is not markup`` check skips a
    redundant ``reply_markup`` update."""
    if isinstance(markup, InlineKeyboardMarkup):
        inline_rows = [[_brand_button(b) for b in row] for row in markup.inline_keyboard]
        changed = any(nb is not ob for nr, orr in zip(inline_rows, markup.inline_keyboard) for nb, ob in zip(nr, orr))
        return markup.model_copy(update={"inline_keyboard": inline_rows}) if changed else markup
    if isinstance(markup, ReplyKeyboardMarkup):
        reply_rows = [[_brand_button(b) for b in row] for row in markup.keyboard]
        changed = any(nb is not ob for nr, orr in zip(reply_rows, markup.keyboard) for nb, ob in zip(nr, orr))
        return markup.model_copy(update={"keyboard": reply_rows}) if changed else markup
    return markup


class _HtmlMarkupBot(Bot):
    """A ``Bot`` that rewrites the legacy ``**bold**`` / ``__italic__`` / ``\\`code\\``` markup to HTML.

    Every ``message.answer`` / ``edit_text`` / ``callback.message.answer`` in the handlers ultimately
    dispatches a ``SendMessage`` / ``EditMessageText`` (etc.) through ``Bot.__call__``. Intercepting that
    single point lets the handlers keep authoring Markdown-ish text unchanged while the wire payload is
    valid HTML — no per-call-site edits, and interpolated names/ids are HTML-escaped centrally (see
    :func:`md_to_html`). Only the ``text`` / ``caption`` fields are touched, and only when the method is
    using the bot's default (HTML) parse mode.
    """

    async def __call__(self, method: TelegramMethod[_T], request_timeout: int | None = None) -> _T:
        updates: dict[str, Any] = {}
        # System-wide branded emoji is a single global kill-switch (settings.bot_use_custom_emoji). When OFF, neither
        # the text converter nor the button-icon branding runs — plain glyphs everywhere (instant rollback lever).
        brand_emoji = settings.bot_use_custom_emoji
        parse_mode = getattr(method, "parse_mode", None)
        if _wants_html_markup(parse_mode):
            for field in ("text", "caption"):
                value = getattr(method, field, None)
                if isinstance(value, str):
                    # A. System-wide TEXT emoji → branded sentinel BEFORE md_to_html, so it flows through the ONE
                    #    balanced ``⟦emoji:…⟧`` → ``<tg-emoji>`` path. The toggle gates only the emoji step; the
                    #    legacy markdown→HTML conversion always runs.
                    prepared = convert_emoji(value) if brand_emoji else value
                    converted = md_to_html(prepared)
                    if converted != value:
                        updates[field] = converted
        # B. System-wide BUTTON emoji → icon_custom_emoji_id (independent of parse_mode: button labels have no
        #    markup, only a leading emoji). Rebuild the markup immutably; unchanged buttons return the original.
        if brand_emoji:
            markup = getattr(method, "reply_markup", None)
            if markup is not None:
                branded = _brand_markup(markup)
                if branded is not markup:
                    updates["reply_markup"] = branded
        if updates:
            method = method.model_copy(update=updates)
        return await super().__call__(method, request_timeout=request_timeout)


def build_bot() -> Bot | None:
    """Construct the aiogram Bot, or None when no bot token is configured.

    HTML parse mode + :class:`_HtmlMarkupBot` render the handlers' ``**bold**`` / ``__italic__`` /
    ``\\`code\\``` markup safely. Legacy ``Markdown`` mode was replaced because command names like
    ``/logout_all`` contain a literal ``_`` that legacy Markdown treats as an unclosed italic and rejects.
    """
    token = settings.telegram_bot_token
    if not token:
        logger.warning("No telegram_bot_token — aiogram command bot disabled (funnel/File Manager offline).")
        return None
    return _HtmlMarkupBot(token=token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))


def build_dispatcher() -> Dispatcher:
    """Construct the Dispatcher with in-memory FSM storage and the funnel + File Manager + settings routers."""
    dp = Dispatcher(storage=MemoryStorage())
    # Log context (0008.76): update_id/user_id/chat_id on every line of an update; the handler name inside.
    dp.update.outer_middleware(UpdateLogContext())
    # Locale middleware (ADR-019): resolve the acting user's UI language into the i18n contextvar BEFORE any
    # handler or router-level middleware runs, so every t("key") renders in the user's language (default uz) with
    # no call-site change. Registered outer on each observer that carries a from_user (successful_payment is a
    # Message). One shared instance — it holds no per-update state.
    locale_mw = LocaleMiddleware()
    dp.message.outer_middleware(locale_mw)
    dp.callback_query.outer_middleware(locale_mw)
    dp.message.middleware(HandlerLogContext())
    dp.callback_query.middleware(HandlerLogContext())
    dp.pre_checkout_query.outer_middleware(locale_mw)
    # Funnel first: /start (login-code + promo deep-link) must win before generic handlers.
    dp.include_router(funnel_router)
    # User settings (/language) — a distinct command surface; order among the real routers is not load-bearing.
    dp.include_router(usersettings_router)
    # Admin console (/getme — bot self-introspection dashboard + its sections), gated on BOT_ADMIN_IDS
    # (fail-closed). The shell router + every self-registered section router are included together, BEFORE the
    # terminal fallback, so a section's ``getme:sec:<id>:*`` callback is matched by its own router.
    for admin_router in build_admin_routers():
        dp.include_router(admin_router)
    dp.include_router(filemanager_router)
    # Stars payments (ADR-018 step 4): pre_checkout_query + successful_payment handlers. Dormant until go-live
    # (no live invoice is sent without a purchase trigger); its update types (pre_checkout / successful_payment
    # message) don't overlap the funnel/File-Manager surface, so those routers are unaffected.
    dp.include_router(payments_router)
    # ADR-027: reel code → copy_message + quality picker (before discovery catch-all).
    dp.include_router(film_delivery_router)
    # ADR-023 #9/#15/#16 — plain text: a bare promo code (the screenshot path, which had NO handler and so
    # answered nothing) or a search. MUST come after the File Manager: this is a catch-all on `F.text`, and
    # the File Manager owns text while an FSM step is live. `StateFilter(None)` is the actual guarantee —
    # the ordering is belt and braces.
    dp.include_router(discovery_router)
    # ADR-023 #6/#7: watch `chat_member` on the gate channel and resume the film the viewer was blocked on.
    # Registering this router is ALSO what makes Telegram send `chat_member` at all — aiogram derives
    # `allowed_updates` from the registered handlers, and that update type is not delivered by default.
    dp.include_router(gate_watch_router)
    dp.include_router(gate_slot_health_router)
    # Fallback LAST: dismiss any callback no live handler matched (stale/renamed inline keyboard) so the
    # client spinner never hangs. Must be included after the real routers — it matches every callback.
    dp.include_router(fallback_router)
    return dp
