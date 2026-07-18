"""Admin bot commands (aiogram) — ``/getme``: a modern, interactive self-introspection panel.

Gated on ``settings.bot_admin_ids`` (BOT_ADMIN_IDS). Empty ⇒ FAIL-CLOSED: no bot admins, so the command (and its
callbacks) are denied for everyone (mirrors the admin_token fail-closed API gate). The panel is built from the live
aiogram ``Bot`` (``get_me`` / ``get_my_commands`` / ``get_chat_menu_button`` / ``get_webhook_info`` /
``get_my_star_balance``) plus a cheap DB probe, so it always reflects the bot's real current config.

The panel is INTERACTIVE (PO UI/UX decision, 2026-07-19 — the static dump scored 55/100 UX, 10/100 modernity):

* human-readable capability lines (friendly localized phrasing, not raw API field names) + actionable warnings;
* a collapsed ``<blockquote expandable>`` with the RAW API flag names for the technical view;
* an extended health block (webhook · Stars balance · DB);
* an inline keyboard: 🔄 refresh (edits in place), 📋 set commands, 🎬 set Mini-App menu, 📋 copy id (CopyText);
* a subtle 🎉 message effect on the initial send (private chat only; effects can't apply to edits);
* optional branded custom-emoji ✅/❌ (config-driven, graceful plain fallback).

The three action callbacks re-render the panel in place (``edit_text``); each RE-CHECKS ``is_bot_admin`` (fail-closed
defence in depth — a stale keyboard on a demoted admin's chat must do nothing). The CopyText button needs no handler.
"""

import logging

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllPrivateChats,
    CallbackQuery,
    CopyTextButton,
    InlineKeyboardButton,
    MenuButtonDefault,
    MenuButtonWebApp,
    Message,
    WebAppInfo,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import text as sql_text

from ..config import get_settings
from ..database import async_session
from .i18n import ordered_locales, t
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

# The command set /getme registers (📋 "Buyruqlarni o'rnat"). Command NAMES are literal (a Telegram command is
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


def is_bot_admin(telegram_id: int) -> bool:
    """True iff ``telegram_id`` is a configured bot admin. Empty admin list ⇒ nobody (fail-closed)."""
    return telegram_id in settings.bot_admin_ids


# ─────────────────────────────── custom-emoji flag rendering ───────────────────────────────


def _flag_mark(ok: bool) -> str:
    """Render a ✅/❌ flag, as a branded custom emoji when configured, else plain.

    The bot owner (Premium) MAY use custom emoji; when ``BOT_BRAND_EMOJI_YES`` / ``BOT_BRAND_EMOJI_NO`` hold real
    custom-emoji document ids, :func:`app.tgbot.markup.custom_emoji` emits the ``⟦emoji:<id>:✅⟧`` sentinel the send
    path rewrites to ``<tg-emoji emoji-id="<id>">✅</tg-emoji>`` (the plain glyph is the mandatory fallback char
    Telegram shows to non-premium viewers / when the id is unavailable). UNSET or a non-numeric id ⇒ plain ✅/❌ —
    we NEVER emit an invalid id. Because it routes through the markup dialect, the tag stays balanced at the send
    boundary like every other message the bot sends.
    """
    glyph = "✅" if ok else "❌"
    emoji_id = settings.bot_brand_emoji_yes if ok else settings.bot_brand_emoji_no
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


async def _gather(bot) -> dict:
    """Fetch every live signal the panel renders. Each remote call degrades to a safe default on error so one
    failing endpoint (e.g. Stars not enabled) never blanks the whole panel."""
    me = await bot.get_me()
    commands = await bot.get_my_commands()
    menu = await bot.get_chat_menu_button()

    try:
        webhook = await bot.get_webhook_info()
    except Exception:  # noqa: BLE001
        logger.debug("getme: get_webhook_info failed", exc_info=True)
        webhook = None

    stars = None
    try:
        stars = (await bot.get_my_star_balance()).amount
    except Exception:  # noqa: BLE001 — Stars may not be enabled for this bot; skip gracefully (rendered as "—")
        logger.debug("getme: get_my_star_balance unavailable", exc_info=True)

    return {
        "me": me,
        "commands": commands,
        "menu": menu,
        "webhook": webhook,
        "stars": stars,
        "db_ok": await _db_ok(),
    }


# ─────────────────────────────── panel rendering ───────────────────────────────


def _capabilities_block(me) -> list[str]:
    """Friendly localized capability lines — the PRIMARY view (not raw API names)."""
    lines = [t("getme.capabilities")]
    for flag, key in _CAP_FLAGS:
        ok = bool(getattr(me, flag, False))
        lines.append(f"{_flag_mark(ok)} {t(key)}")
    return lines


def _warnings_block(data: dict) -> list[str]:
    """Actionable ⚠️ hints for the gaps an admin should close (empty commands, non-web-app menu button)."""
    out: list[str] = []
    if not data["commands"]:
        out.append(t("getme.warn.no_commands"))
    menu_type = getattr(data["menu"], "type", None)
    if menu_type != "web_app":
        out.append(t("getme.warn.menu_not_webapp"))
    return out


def _health_block(data: dict) -> list[str]:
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


def _raw_flags_blockquote(me) -> list[str]:
    """The RAW Bot-API flag names (technical view) as ``>>> `` marker lines → one collapsed expandable blockquote.

    ``md_to_html`` wraps a contiguous ``>>> `` run in a single balanced ``<blockquote expandable>`` (see
    :mod:`app.tgbot.markup`), so the raw detail is available on tap but collapsed by default. The flag names are
    literal Bot-API identifiers (trusted, no interpolation needed) rendered in ``code``.
    """
    lines = [f">>> {t('getme.raw.title')}"]
    for flag, _key in _CAP_FLAGS:
        mark = "✅" if bool(getattr(me, flag, False)) else "❌"
        lines.append(f">>> {mark} `{flag}`")
    return lines


def _panel_text(data: dict) -> str:
    """Assemble the full panel body (author Markdown-ish dialect + ``>>> `` blockquote + ⟦emoji⟧ markers).

    Everything routes through the normal send path (``_HtmlMarkupBot`` → ``md_to_html``): the ``**bold**`` /
    `` `code` `` markers, the ``>>> `` blockquote run, AND the branded-custom-emoji sentinel are all converted at the
    single send boundary, so the balance invariant holds for the whole message. Interpolated user values (username,
    first_name) are ``md_escape``'d; the raw flag names + emoji ids are trusted (literal Bot-API identifiers / digit
    ids validated in :func:`app.tgbot.markup.custom_emoji`)."""
    me = data["me"]
    identity = f"@{md_escape(me.username or '')} · `{me.id}`\n{md_escape(me.first_name or '')}"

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
            t("getme.menu_button", menu=getattr(data["menu"], "type", "?")),
        ]
    )
    blocks.append(_health_block(data))
    blocks.append(_raw_flags_blockquote(me))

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


async def _apply_commands(bot) -> None:
    """Register the managed command set per-language (uz/ru/en/kk) — fixes the "0 commands" gap.

    Each language gets its own localized descriptions via ``set_my_commands(language_code=…)``; ``ordered_locales()``
    keeps this in lock-step with whichever locales ship. The command NAMES stay literal. Scoped to all private chats
    (the funnel is DM-only) so the menu appears exactly where users interact with the bot.
    """
    for locale in ordered_locales():
        commands = [
            BotCommand(command=name, description=t(desc_key, locale=locale)) for name, desc_key in _MANAGED_COMMANDS
        ]
        await bot.set_my_commands(
            commands,
            scope=BotCommandScopeAllPrivateChats(),
            language_code=locale,
        )


async def _apply_menu(bot) -> bool:
    """Set the Mini-App menu button to a WebApp when ``web_base_url`` is https, else reset to default.

    Returns True when a WebApp menu was set, False when it fell back to default (caller toasts accordingly). This
    fixes the "menu button = commands" gap (the default menu shows the command list, not the Mini App).
    """
    url = settings.web_base_url
    if url.startswith("https://"):
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(text=t("getme.menu.webapp_label"), web_app=WebAppInfo(url=url))
        )
        return True
    await bot.set_chat_menu_button(menu_button=MenuButtonDefault())
    return False


async def _render_panel_edit(callback: CallbackQuery) -> None:
    """Re-fetch every signal and EDIT the panel message in place. Handles "message not modified" gracefully."""
    data = await _gather(callback.bot)
    try:
        await callback.message.edit_text(_panel_text(data), reply_markup=_panel_keyboard(data["me"].id))
    except TelegramBadRequest as exc:
        # A refresh with no changed content raises "message is not modified" — benign; just stop the spinner.
        if "message is not modified" not in str(exc).lower():
            raise


# ─────────────────────────────── handlers ───────────────────────────────


@router.message(Command("getme"))
async def getme_command(message: Message) -> None:
    """Admin-only: the interactive bot self-introspection panel. Initial send carries the 🎉 message effect."""
    if not is_bot_admin(message.from_user.id):
        # Fail-closed: unset admin list or a non-admin caller is denied. A brief notice (not silent) so the admin
        # who set it up knows the command exists but their id is not in BOT_ADMIN_IDS.
        await message.answer(t("admin.denied"))
        return

    data = await _gather(message.bot)
    await message.answer(
        _panel_text(data),
        reply_markup=_panel_keyboard(data["me"].id),
        message_effect_id=_MESSAGE_EFFECT_CELEBRATE,  # private chat only; ignored on edits (refresh has none)
    )


@router.callback_query(F.data == _CB_REFRESH)
async def getme_refresh(callback: CallbackQuery) -> None:
    """🔄 Refresh: re-fetch getMe/commands/menu/health and edit the panel in place. Admin-gated (fail-closed)."""
    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    await _render_panel_edit(callback)
    await callback.answer(t("getme.toast.refreshed"))


@router.callback_query(F.data == _CB_SETCMDS)
async def getme_set_commands(callback: CallbackQuery) -> None:
    """📋 Register the localized command set per language, then re-render. Admin-gated (fail-closed)."""
    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    await _apply_commands(callback.bot)
    await _render_panel_edit(callback)
    await callback.answer(t("getme.toast.commands_set"))


@router.callback_query(F.data == _CB_SETMENU)
async def getme_set_menu(callback: CallbackQuery) -> None:
    """🎬 Set the Mini-App menu button (WebApp when https, else default), then re-render. Admin-gated."""
    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    set_webapp = await _apply_menu(callback.bot)
    await _render_panel_edit(callback)
    await callback.answer(
        t("getme.toast.menu_set") if set_webapp else t("getme.toast.menu_needs_https"), show_alert=not set_webapp
    )
