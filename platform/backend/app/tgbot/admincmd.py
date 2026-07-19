"""Admin bot commands (aiogram) — ``/getme``: a modern, interactive self-introspection panel.

Gated on ``settings.bot_admin_ids`` (BOT_ADMIN_IDS). Empty ⇒ FAIL-CLOSED: no bot admins, so the command (and its
callbacks) are denied for everyone (mirrors the admin_token fail-closed API gate). The panel is built from the live
aiogram ``Bot`` (``get_me`` / ``get_my_commands`` / ``get_chat_menu_button`` / ``get_webhook_info`` /
``get_my_star_balance``) plus a cheap DB probe, so it always reflects the bot's real current config.

The panel is INTERACTIVE (PO UI/UX decision, 2026-07-19 — the static dump scored 55/100 UX, 10/100 modernity):

* human-readable capability lines (friendly localized phrasing, not raw API field names) + actionable warnings;
* a collapsed ``<blockquote expandable>`` with the RAW API flag names for the technical view;
* an extended health block (webhook · Stars balance · DB);
* an inline keyboard: 🔄 refresh (edits in place), 📝 set commands, 🎬 set Mini-App menu, 📎 copy id (CopyText);
* a subtle 🎉 message effect on the initial send (private chat only; effects can't apply to edits);
* optional branded custom-emoji ✅/❌ (config-driven, graceful plain fallback).

The three action callbacks re-render the panel in place (``edit_text``); each RE-CHECKS ``is_bot_admin`` (fail-closed
defence in depth — a stale keyboard on a demoted admin's chat must do nothing). The CopyText button needs no handler.
"""

import asyncio
import logging
from typing import Any, TypedDict

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllPrivateChats,
    CallbackQuery,
    CopyTextButton,
    InlineKeyboardButton,
    LinkPreviewOptions,
    MenuButtonDefault,
    MenuButtonWebApp,
    Message,
    ReactionTypeEmoji,
    WebAppInfo,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import text as sql_text

from ..config import get_settings
from ..database import async_session
from .i18n import current_locale, ordered_locales, t
from .emoji_base import resolve_emoji_id
from .markup import custom_emoji, md_escape

settings = get_settings()
logger = logging.getLogger("tezkino.tgbot.admin")

router = Router(name="admincmd")
# Private-chat only (parity with the funnel/File-Manager routers — the bot is a DM funnel; an admin runs /getme
# from their DM). Also guarantees ``from_user`` is set. The callback filter mirrors it.
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

# Celebratory 🎉 message-effect id (Telegram premium message effects; stable well-known id). Applied on the INITIAL
# /getme send only — Bot API does not allow message effects on edits, so the refresh re-render has no effect.
_MESSAGE_EFFECT_CELEBRATE = "5104841245755180586"  # 🎉

# Subtle "acknowledged" reaction (Bot API 7.0 setMessageReaction) set on the ADMIN'S /getme command message after the
# panel is sent — a modern, zero-cost receipt. Best-effort: reactions can fail (permissions / message deleted), so the
# call is wrapped in try/except and never breaks the command. No i18n (it is a bare emoji).
_ACK_REACTION_EMOJI = "👀"

# Callback data (namespaced ``getme:``). The CopyText button carries no callback (Telegram copies client-side).
_CB_PREFIX = "getme:"
_CB_REFRESH = f"{_CB_PREFIX}refresh"
_CB_SETCMDS = f"{_CB_PREFIX}setcmds"
_CB_SETMENU = f"{_CB_PREFIX}setmenu"

# The five getMe capability flags, in a stable display order, paired with the i18n key of their friendly line.
# The RAW Bot-API field name (used verbatim in the collapsed technical blockquote) is the tuple's first element;
# the human-readable line is ``t(key)``. ``ok_when`` flags the semantic — a flag that is False-good vs True-good is
# uniform here (all five read "✅ when True is the enabled/present state").
_CAP_FLAGS: tuple[tuple[str, str], ...] = (
    ("can_join_groups", "getme.cap.join_groups"),
    ("can_read_all_group_messages", "getme.cap.read_all"),
    ("supports_inline_queries", "getme.cap.inline"),
    ("can_connect_to_business", "getme.cap.business"),
    ("has_main_web_app", "getme.cap.web_app"),
)

# The command set /getme registers (📝 "Buyruqlarni o'rnat"). Command NAMES are literal (a Telegram command is
# ``[a-z0-9_]``); the DESCRIPTIONS are i18n'd short strings, registered per-language via set_my_commands's
# ``language_code``. Order here is the order shown in the Telegram command menu.
_MANAGED_COMMANDS: tuple[tuple[str, str], ...] = (
    ("start", "cmd.start"),
    ("help", "cmd.help"),
    ("web", "cmd.web"),
    ("login", "cmd.login"),
    ("language", "cmd.language"),
    ("myfiles", "cmd.myfiles"),
    ("folders", "cmd.folders"),
    ("newfolder", "cmd.newfolder"),
)


# Friendly localized labels for the menu-button type in the PRIMARY view. The RAW Bot-API token
# (``web_app`` / ``commands`` / ``default``) is mapped to a human string via i18n; an UNKNOWN token falls back to
# the raw token itself (never blank). The RAW token stays available in the collapsed technical blockquote, and the
# warning comparison logic stays on the real type — this map is display-only.
_MENU_TYPE_LABEL_KEYS: dict[str, str] = {
    "web_app": "getme.menu.type.web_app",
    "commands": "getme.menu.type.commands",
    "default": "getme.menu.type.default",
}


class PanelData(TypedDict):
    """The typed dict :func:`_gather` returns — the render layer's dict-key contract, made explicit.

    ``me`` is the ``get_me`` result (a ``User``); ``commands`` the effective ``BotCommand`` list a DM user sees;
    ``menu`` the ``MenuButton`` (its ``.type`` is a ``MenuButtonType`` StrEnum); ``webhook`` the ``WebhookInfo`` or
    ``None`` (endpoint degraded); ``stars`` the Stars balance amount or ``None`` (unavailable); ``db_ok`` the DB
    liveness flag. Optional endpoints degrade to ``None`` / ``False`` so one failure never blanks the panel.
    """

    me: Any
    commands: list[Any]
    menu: Any
    webhook: Any | None
    stars: int | None
    db_ok: bool


def is_bot_admin(telegram_id: int) -> bool:
    """True iff ``telegram_id`` is a configured bot admin. Empty admin list ⇒ nobody (fail-closed)."""
    return telegram_id in settings.bot_admin_ids


# ─────────────────────────────── custom-emoji flag rendering ───────────────────────────────


def _flag_mark(ok: bool) -> str:
    """Render a ✅/❌ flag as a branded (premium) custom emoji when available, else plain.

    The glyph is resolved to a custom-emoji document id through the prioritized emoji base
    (:func:`app.tgbot.emoji_base.resolve_emoji_id` — TgAndroidIcons → tgmacicons → RestrictedEmoji, and extensible
    via ``emoji_base.json``), and :func:`app.tgbot.markup.custom_emoji` emits the ``⟦emoji:<id>:glyph⟧`` sentinel
    the send path rewrites to ``<tg-emoji emoji-id="<id>">glyph</tg-emoji>``. The plain glyph is the mandatory
    Telegram fallback shown to non-premium viewers and when the bot owner's Premium lapses (e.g. after 6 years),
    so it degrades gracefully with no code change. ``BOT_USE_CUSTOM_EMOJI=false`` (or no pack carrying the glyph)
    ⇒ plain ✅/❌. Routed through the markup dialect, so the tag stays balanced at the send boundary.
    """
    glyph = "✅" if ok else "❌"
    if not settings.bot_use_custom_emoji:
        return glyph
    emoji_id = resolve_emoji_id(glyph)
    if not emoji_id:
        return glyph
    return custom_emoji(emoji_id, glyph)


# ─────────────────────────────── data gathering ───────────────────────────────


async def _db_ok() -> bool:
    """Cheap DB liveness probe: ``SELECT 1``. True ⇒ reachable, False ⇒ any error (surfaced as ❌ in the panel)."""
    try:
        async with async_session() as db:
            await db.execute(sql_text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 — a health probe must degrade, never crash the panel render
        logger.warning("getme: DB health probe failed", exc_info=True)
        return False


async def _read_effective_commands(bot: Bot) -> list[BotCommand]:
    """Read the commands a DM user actually SEES, not the (usually empty) default scope.

    ``_apply_commands`` writes to ``BotCommandScopeAllPrivateChats`` per language, so the panel MUST read at that
    same scope or it forever reports "0 ta" and the empty-commands warning never clears (live E2E bug 1). The count
    is language-independent (the same 8 commands per locale), so we read with the acting admin's current locale.
    If that scope is empty we fall back to the DEFAULT scope, so a deployment that registered default-scope commands
    still reports correctly. Returns the effective command list (possibly empty).
    """
    scoped = await bot.get_my_commands(
        scope=BotCommandScopeAllPrivateChats(),
        language_code=current_locale.get(),
    )
    if scoped:
        return scoped
    # Fall back to the default scope (no scope / no language) — covers a bot whose commands live there.
    return await bot.get_my_commands()


async def _gather(bot: Bot, admin_id: int) -> PanelData:
    """Fetch every live signal the panel renders CONCURRENTLY, at the SCOPE a DM user actually gets.

    ``admin_id`` scopes the menu-button read to the acting admin's chat so it round-trips with the scoped WRITE in
    :func:`_apply_menu` (bug 2 — the GLOBAL default get/set does not round-trip: a global-default WebApp menu is
    reported back as the built-in ``commands`` fallback).

    The six probes run in parallel via :func:`asyncio.gather` (``return_exceptions=True``), turning the old ~600-1300ms
    serial fan-out into one round-trip's worth of latency. The per-endpoint degrade behavior is IDENTICAL to the serial
    version: ``get_me`` / ``get_my_commands`` / ``get_chat_menu_button`` are the required trio — a failure there
    re-raises (a panel without identity/commands/menu is not worth rendering); the OPTIONAL trio (webhook / Stars / DB)
    each degrade to ``None`` / ``False`` and log, so one failing endpoint (e.g. Stars not enabled) never blanks the
    whole panel or fails the whole gather.
    """
    me_r, commands_r, menu_r, webhook_r, stars_r, db_r = await asyncio.gather(
        bot.get_me(),
        _read_effective_commands(bot),
        bot.get_chat_menu_button(chat_id=admin_id),
        bot.get_webhook_info(),
        bot.get_my_star_balance(),
        _db_ok(),
        return_exceptions=True,
    )

    # Required trio: re-raise on failure (parity with the serial ``await`` that had no try/except around these).
    # Narrowed one-by-one (not in a loop) so the types flow into the ``PanelData`` construction below.
    if isinstance(me_r, BaseException):
        raise me_r
    if isinstance(commands_r, BaseException):
        raise commands_r
    if isinstance(menu_r, BaseException):
        raise menu_r

    # Optional: webhook degrades to None (rendered as "status unknown").
    webhook: Any | None = webhook_r
    if isinstance(webhook_r, BaseException):
        logger.debug("getme: get_webhook_info failed", exc_info=webhook_r)
        webhook = None

    # Optional: Stars may not be enabled for this bot; skip gracefully (rendered as "unavailable").
    stars: int | None
    if isinstance(stars_r, BaseException):
        logger.debug("getme: get_my_star_balance unavailable", exc_info=stars_r)
        stars = None
    else:
        stars = stars_r.amount

    # Optional: the DB probe already swallows its own errors (returns False), but guard the gather slot defensively.
    db_ok: bool
    if isinstance(db_r, BaseException):
        logger.warning("getme: DB health probe failed", exc_info=db_r)
        db_ok = False
    else:
        db_ok = bool(db_r)

    return PanelData(
        me=me_r,
        commands=commands_r,
        menu=menu_r,
        webhook=webhook,
        stars=stars,
        db_ok=db_ok,
    )


# ─────────────────────────────── panel rendering ───────────────────────────────


def _capabilities_block(me: Any) -> list[str]:
    """Friendly localized capability lines — the PRIMARY view (not raw API names).

    ``has_main_web_app`` is always ❌ and the admin CANNOT fix it from the panel (it is a BotFather global setting),
    so when that ONE flag is False we append a short dim hint pointing the admin to BotFather — otherwise it is an
    unexplained dead-end red ❌ (item 5). The other flags stay plain.
    """
    lines = [t("getme.capabilities")]
    for flag, key in _CAP_FLAGS:
        ok = bool(getattr(me, flag, False))
        line = f"{_flag_mark(ok)} {t(key)}"
        if flag == "has_main_web_app" and not ok:
            line += t("getme.cap.web_app_hint")
        lines.append(line)
    return lines


def _menu_type(data: PanelData) -> str:
    """The menu-button type as its clean Bot-API string (``web_app`` / ``commands`` / ``default``).

    ``get_chat_menu_button`` returns a ``MenuButton`` whose ``.type`` is a ``MenuButtonType`` StrEnum; ``str(enum)``
    would print the ugly ``MenuButtonType.WEB_APP`` repr, so we take ``.value`` when present. Robust to a plain
    string too (the fakes / a default). This is the REAL type — the warning comparison stays on it, not the label.
    """
    raw = getattr(data["menu"], "type", "?")
    return getattr(raw, "value", raw)


def _menu_label(data: PanelData) -> str:
    """The friendly localized menu-button label for the PRIMARY view (item 4).

    Maps the RAW Bot-API token (``web_app`` / ``commands`` / ``default``) to a human uz string via i18n; an UNKNOWN
    token (a future Bot-API value) falls back to the raw token itself — never blank. The RAW token is preserved in
    the collapsed technical blockquote, and :func:`_menu_type` (the real type) still drives the warning logic.
    """
    raw = _menu_type(data)
    key = _MENU_TYPE_LABEL_KEYS.get(raw)
    return t(key) if key else raw


def _warnings_block(data: PanelData) -> list[str]:
    """Actionable ⚠️ hints for the gaps an admin should close (empty commands, non-web-app menu button)."""
    out: list[str] = []
    if not data["commands"]:
        out.append(t("getme.warn.no_commands"))
    if _menu_type(data) != "web_app":
        out.append(t("getme.warn.menu_not_webapp"))
    return out


def _health_block(data: PanelData) -> list[str]:
    """Extended health: webhook · Stars balance · DB — each a compact localized line."""
    webhook = data["webhook"]
    if webhook is None:
        webhook_line = t("getme.health.webhook_unknown")
    elif getattr(webhook, "url", ""):
        webhook_line = t(
            "getme.health.webhook_set",
            pending=getattr(webhook, "pending_update_count", 0),
        )
    else:
        # No webhook url ⇒ the bot is on long-polling (getUpdates), which is exactly the hybrid design.
        webhook_line = t("getme.health.webhook_polling")

    stars = data["stars"]
    stars_line = t("getme.health.stars", amount=stars) if stars is not None else t("getme.health.stars_unavailable")
    db_line = t("getme.health.db_ok") if data["db_ok"] else t("getme.health.db_error")

    return [t("getme.health.title"), webhook_line, stars_line, db_line]


def _raw_flags_blockquote(data: PanelData) -> list[str]:
    """The RAW Bot-API flag names (technical view) as ``>>> `` marker lines → one collapsed expandable blockquote.

    ``md_to_html`` wraps a contiguous ``>>> `` run in a single balanced ``<blockquote expandable>`` (see
    :mod:`app.tgbot.markup`), so the raw detail is available on tap but collapsed by default. The flag names are
    literal Bot-API identifiers (trusted, no interpolation needed) rendered in ``code``. The RAW menu-button token is
    also surfaced here (item 4) so nothing is lost when the primary view shows the friendly localized label instead.
    """
    lines = [f">>> {t('getme.raw.title')}"]
    for flag, _key in _CAP_FLAGS:
        mark = "✅" if bool(getattr(data["me"], flag, False)) else "❌"
        lines.append(f">>> {mark} `{flag}`")
    # The raw menu-button token (``web_app`` / ``commands`` / ``default``) inside a ``code`` span — a trusted Bot-API
    # StrEnum value, rendered verbatim exactly like the flag names above (NOT md_escape'd: the ``_`` must stay literal
    # inside the code span, and a StrEnum value never carries markup metacharacters).
    lines.append(f">>> {t('getme.raw.menu_button', raw=_menu_type(data))}")
    return lines


def _panel_text(data: PanelData) -> str:
    """Assemble the full panel body (author Markdown-ish dialect + ``>>> `` blockquote + ⟦emoji⟧ markers).

    Everything routes through the normal send path (``_HtmlMarkupBot`` → ``md_to_html``): the ``**bold**`` /
    `` `code` `` markers, the ``>>> `` blockquote run, AND the branded-custom-emoji sentinel are all converted at the
    single send boundary, so the balance invariant holds for the whole message. Interpolated user values (username,
    first_name) are ``md_escape``'d; the raw flag names + emoji ids are trusted (literal Bot-API identifiers / digit
    ids validated in :func:`app.tgbot.markup.custom_emoji`)."""
    me = data["me"]
    # Guard the identity line (item 6c): when the username is empty, omit the bare "@ · " mention (an empty
    # ``@`` looks broken) and show just the id; the name line stays below regardless.
    if me.username:
        identity = f"@{md_escape(me.username)} · `{me.id}`\n{md_escape(me.first_name or '')}"
    else:
        identity = f"`{me.id}`\n{md_escape(me.first_name or '')}"

    blocks: list[list[str]] = [
        [t("getme.title")],
        [identity],
        _capabilities_block(me),
    ]
    warnings = _warnings_block(data)
    if warnings:
        blocks.append(warnings)
    blocks.append(
        [
            t("getme.commands", count=len(data["commands"])),
            # PRIMARY view shows the friendly localized menu label (item 4); the RAW token lives in the technical
            # blockquote. ``menu`` is a trusted mapping value or the raw API token, both interpolation-safe.
            t("getme.menu_button", menu=_menu_label(data)),
        ]
    )
    blocks.append(_health_block(data))
    blocks.append(_raw_flags_blockquote(data))

    # Join blocks with a blank line; lines within a block with a single newline.
    return "\n\n".join("\n".join(block) for block in blocks)


def _panel_keyboard(bot_id: int):
    """The interactive inline keyboard: refresh · set commands · set menu · copy id (CopyText)."""
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text=t("getme.btn.refresh"), callback_data=_CB_REFRESH),
        InlineKeyboardButton(text=t("getme.btn.copy_id"), copy_text=CopyTextButton(text=str(bot_id))),
    )
    kb.row(
        InlineKeyboardButton(text=t("getme.btn.set_commands"), callback_data=_CB_SETCMDS),
        InlineKeyboardButton(text=t("getme.btn.set_menu"), callback_data=_CB_SETMENU),
    )
    return kb.as_markup()


# ─────────────────────────────── actions (shared by callbacks) ───────────────────────────────


async def _apply_commands(bot: Bot) -> int:
    """Register the managed command set per-language (uz/ru/en/kk) CONCURRENTLY — fixes the "0 commands" gap.

    Each language gets its own localized descriptions via ``set_my_commands(language_code=…)``; ``ordered_locales()``
    keeps this in lock-step with whichever locales ship. The command NAMES stay literal. Scoped to all private chats
    (the funnel is DM-only) so the menu appears exactly where users interact with the bot. The per-locale writes are
    independent, so they run in parallel via :func:`asyncio.gather`. Returns the number of managed commands (per
    locale) for the caller's audit-log line.
    """

    async def _set_for(locale: str) -> None:
        commands = [
            BotCommand(command=name, description=t(desc_key, locale=locale)) for name, desc_key in _MANAGED_COMMANDS
        ]
        await bot.set_my_commands(commands, scope=BotCommandScopeAllPrivateChats(), language_code=locale)

    await asyncio.gather(*(_set_for(locale) for locale in ordered_locales()))
    return len(_MANAGED_COMMANDS)


async def _apply_menu(bot: Bot, admin_id: int) -> bool:
    """Set the Mini-App menu button to a WebApp when ``web_base_url`` is https, else reset to default.

    Scoped to the acting admin's chat (``chat_id=admin_id``), NOT the global default. Bug 2: a GLOBAL-default
    ``setChatMenuButton(MenuButtonWebApp)`` does not round-trip through ``getChatMenuButton`` (with no chat_id) — the
    server reports it back as the built-in ``commands`` fallback, so the panel could never confirm its own write.
    Scoping the SET to the admin's chat (matched by the scoped READ in :func:`_gather`) is symmetric AND lets the
    admin actually see the Mini App button appear in their own chat. Returns True when a WebApp menu was set, False
    when it fell back to default (caller toasts accordingly).
    """
    url = settings.web_base_url
    if url.startswith("https://"):
        await bot.set_chat_menu_button(
            chat_id=admin_id,
            menu_button=MenuButtonWebApp(text=t("getme.menu.webapp_label"), web_app=WebAppInfo(url=url)),
        )
        return True
    await bot.set_chat_menu_button(chat_id=admin_id, menu_button=MenuButtonDefault())
    return False


# A no-change refresh is BENIGN — the panel is already current; swallow it and let the caller toast normally.
_EDIT_NOT_MODIFIED = "message is not modified"
# The panel message is gone / uneditable (deleted server-side, or too old to edit) — degrade to a "re-run /getme"
# toast instead of re-raising (item 2). Same treatment an InaccessibleMessage / None gets (item 1).
_EDIT_STALE_ERRORS: tuple[str, ...] = (
    "message to edit not found",  # the panel message was deleted server-side
    "message can't be edited",  # too old / not editable by the bot anymore
)


async def _render_panel_edit(callback: CallbackQuery) -> bool:
    """Re-fetch every signal (scoped to the acting admin's chat) and EDIT the panel message in place.

    Returns True when the panel is current (edited, or an unchanged no-op), False when it was too old / gone and the
    admin was toasted to re-run ``/getme``.

    Item 1 (crash fix): ``callback.message`` can be an aiogram ``InaccessibleMessage`` (no ``edit_text`` →
    ``AttributeError``) or ``None`` when the admin taps a button on a panel older than 48h — the old
    ``except TelegramBadRequest`` did NOT catch that, so it escaped as an uncaught crash. Guarding on :class:`Message`
    first turns it into a "panel too old, re-run /getme" toast. Item 2: "message to edit not found" / "message can't
    be edited" degrade to the same toast; "message is not modified" is a benign no-op; any other ``TelegramBadRequest``
    re-raises.

    The ``callback.from_user.id`` is the acting admin's chat id — it scopes the menu-button read so it round-trips
    with the scoped write (bug 2).
    """
    message = callback.message
    if not isinstance(message, Message):
        # InaccessibleMessage (panel older than 48h) or None — no editable message to update.
        await callback.answer(t("getme.toast.stale"), show_alert=True)
        return False

    bot = callback.bot
    assert bot is not None  # always bound while a handler is running
    data = await _gather(bot, callback.from_user.id)
    try:
        await message.edit_text(_panel_text(data), reply_markup=_panel_keyboard(data["me"].id))
    except TelegramBadRequest as exc:
        text = str(exc).lower()
        if _EDIT_NOT_MODIFIED in text:
            return True  # benign no-op — panel already current; caller's success toast still fires
        if any(needle in text for needle in _EDIT_STALE_ERRORS):
            await callback.answer(t("getme.toast.stale"), show_alert=True)
            return False
        raise
    return True


# ─────────────────────────────── handlers ───────────────────────────────


async def _ack_reaction(message: Message, bot: Bot) -> None:
    """Set a subtle 👀 "acknowledged" reaction on the admin's /getme message (Bot API 7.0, item 8).

    Best-effort receipt: reactions can fail (the message was deleted, or reaction perms), so this is wrapped so it
    NEVER breaks the command. No i18n — it is a bare emoji.
    """
    try:
        await bot.set_message_reaction(
            chat_id=message.chat.id,
            message_id=message.message_id,
            reaction=[ReactionTypeEmoji(emoji=_ACK_REACTION_EMOJI)],
        )
    except Exception:  # noqa: BLE001 — a cosmetic reaction must never break the command
        logger.debug("getme: set_message_reaction failed", exc_info=True)


@router.message(Command("getme"))
async def getme_command(message: Message) -> None:
    """Admin-only: the interactive bot self-introspection panel. Initial send carries the 🎉 message effect."""
    assert message.from_user is not None  # router's PRIVATE-chat filter guarantees from_user is set
    if not is_bot_admin(message.from_user.id):
        # Fail-closed: unset admin list or a non-admin caller is denied. A brief notice (not silent) so the admin
        # who set it up knows the command exists but their id is not in BOT_ADMIN_IDS.
        await message.answer(t("admin.denied"))
        return

    bot = message.bot  # always bound while a handler is running; narrowed for the typed Bot API calls
    assert bot is not None
    data = await _gather(bot, message.from_user.id)
    await message.answer(
        _panel_text(data),
        reply_markup=_panel_keyboard(data["me"].id),
        message_effect_id=_MESSAGE_EFFECT_CELEBRATE,  # private chat only; ignored on edits (refresh has none)
        # Item 9: defensively disable any link preview — the panel can carry a URL (webhook / web_app), and a stray
        # preview card would clutter it. A modern Bot API 7.0 touch.
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )
    # Item 8: a subtle 👀 receipt on the admin's command message (best-effort, never breaks the command).
    await _ack_reaction(message, bot)


@router.callback_query(F.data == _CB_REFRESH)
async def getme_refresh(callback: CallbackQuery) -> None:
    """🔄 Refresh: re-fetch getMe/commands/menu/health and edit the panel in place. Admin-gated (fail-closed)."""
    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    if await _render_panel_edit(callback):  # False ⇒ stale panel, already toasted "re-run /getme"
        await callback.answer(t("getme.toast.refreshed"))


@router.callback_query(F.data == _CB_SETCMDS)
async def getme_set_commands(callback: CallbackQuery) -> None:
    """📝 Register the localized command set per language, then re-render. Admin-gated (fail-closed)."""
    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    bot = callback.bot
    assert bot is not None  # always bound while a handler is running
    count = await _apply_commands(bot)
    # Audit trail (item 7b): record the acting admin + what changed — a forensic log of admin mutations.
    logger.info("getme: admin %s set %d commands (per locale)", callback.from_user.id, count)
    if await _render_panel_edit(callback):  # False ⇒ stale panel, already toasted "re-run /getme"
        await callback.answer(t("getme.toast.commands_set"))


@router.callback_query(F.data == _CB_SETMENU)
async def getme_set_menu(callback: CallbackQuery) -> None:
    """🎬 Set the Mini-App menu button (WebApp when https, else default), then re-render. Admin-gated."""
    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    bot = callback.bot
    assert bot is not None  # always bound while a handler is running
    set_webapp = await _apply_menu(bot, callback.from_user.id)
    # Audit trail (item 7b): record the acting admin + the resulting menu state (web_app vs default).
    logger.info("getme: admin %s set menu=%s", callback.from_user.id, "web_app" if set_webapp else "default")
    if not await _render_panel_edit(callback):  # False ⇒ stale panel, already toasted "re-run /getme"
        return
    await callback.answer(
        t("getme.toast.menu_set") if set_webapp else t("getme.toast.menu_needs_https"), show_alert=not set_webapp
    )
