"""Admin ``/getme`` console SHELL — the navigable, extensible dashboard (Phase 1 of the 24-feature build).

``/getme`` renders a compact **dashboard**: identity header, a rolled-up health verdict, the actionable warnings,
and a navigation grid built dynamically from the section registry (:data:`app.tgbot.admin.sections.SECTIONS`). A
``getme:nav:<id>`` tap edits the panel in place to that section's sub-panel (its ``render`` + ``keyboard`` + a ⬅️
back button); ``getme:nav:home`` returns to the dashboard. Sections are separate self-registering modules — the
shell knows nothing about any specific section beyond the contract in ``sections/base.py``.

Gated on ``settings.bot_admin_ids`` (BOT_ADMIN_IDS). Empty ⇒ FAIL-CLOSED: the command AND every callback are denied
(mirrors the admin_token fail-closed API gate; a stale keyboard on a demoted admin's chat must do nothing). The shell
owns the shared infrastructure ALL sections reuse: the ONE ``_gather`` (get_me / commands / menu / webhook / stars /
db, run once via ``asyncio.gather`` and passed to sections as ``PanelContext.signals``), the crash-guard for a panel
older than 48h, the ``edit_text`` error handling, the audit-log + confirm helpers for mutations, the 🎉 message
effect + 👀 reaction on the initial send, and ``LinkPreviewOptions``.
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
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    MenuButtonDefault,
    MenuButtonWebApp,
    Message,
    ReactionTypeEmoji,
    WebAppInfo,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import text as sql_text

from ...config import get_settings
from ...database import async_session
from ..i18n import current_locale, ordered_locales, t
from ..markup import md_escape
from .sections import SECTIONS
from .sections.base import PanelContext, Section, ordered_sections

settings = get_settings()
logger = logging.getLogger("tezkino.tgbot.admin")

router = Router(name="admincmd")
# Private-chat only (parity with the funnel/File-Manager routers — the bot is a DM funnel; an admin runs /getme
# from their DM). Also guarantees ``from_user`` is set. The callback filter mirrors it. Section routers set the
# SAME filter (see sections/base.py + each section module).
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

# Celebratory 🎉 message-effect id (Telegram premium message effects; stable well-known id). Applied on the INITIAL
# /getme send only — Bot API does not allow message effects on edits, so the refresh re-render has no effect.
_MESSAGE_EFFECT_CELEBRATE = "5104841245755180586"  # 🎉

# Subtle "acknowledged" reaction (Bot API 7.0 setMessageReaction) set on the ADMIN'S /getme command message after
# the panel is sent — a modern, zero-cost receipt. Best-effort: reactions can fail (permissions / message deleted),
# so the call is wrapped in try/except and never breaks the command. No i18n (it is a bare emoji).
_ACK_REACTION_EMOJI = "👀"

# Callback data (namespaced ``getme:``). Navigation: ``getme:nav:<section_id>`` (``home`` = the dashboard). Section
# actions live under ``getme:sec:<id>:<action>`` (owned by the section's own router). The CopyText button carries no
# callback (Telegram copies client-side).
_CB_PREFIX = "getme:"
_CB_NAV_PREFIX = f"{_CB_PREFIX}nav:"
_CB_NAV_HOME = f"{_CB_NAV_PREFIX}home"
_CB_REFRESH = f"{_CB_PREFIX}refresh"


class PanelData(TypedDict):
    """The typed dict :func:`_gather` returns — the render/section dict-key contract, made explicit.

    ``me`` is the ``get_me`` result (a ``User``); ``commands`` the effective ``BotCommand`` list a DM user sees;
    ``menu`` the ``MenuButton`` (its ``.type`` is a ``MenuButtonType`` StrEnum); ``webhook`` the ``WebhookInfo`` or
    ``None`` (endpoint degraded); ``stars`` the Stars balance amount or ``None`` (unavailable); ``db_ok`` the DB
    liveness flag. Optional endpoints degrade to ``None`` / ``False`` so one failure never blanks the panel. This is
    the shape of :attr:`app.tgbot.admin.sections.base.PanelContext.signals` handed to every section.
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


# ─────────────────────────────── data gathering (shared by every section) ───────────────────────────────


async def _db_ok() -> bool:
    """Cheap DB liveness probe: ``SELECT 1``. True ⇒ reachable, False ⇒ any error (surfaced as ❌ in a section)."""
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
    """Fetch every live signal the console renders CONCURRENTLY, at the SCOPE a DM user actually gets.

    Run ONCE per interaction (command or nav callback); the result is passed to every section via
    :attr:`PanelContext.signals`, so a section never re-fetches a shared probe.

    ``admin_id`` scopes the menu-button read to the acting admin's chat so it round-trips with the scoped WRITE in
    :func:`_apply_menu` (bug 2 — the GLOBAL default get/set does not round-trip: a global-default WebApp menu is
    reported back as the built-in ``commands`` fallback).

    The six probes run in parallel via :func:`asyncio.gather` (``return_exceptions=True``). The per-endpoint degrade
    behavior: ``get_me`` / ``get_my_commands`` / ``get_chat_menu_button`` are the required trio — a failure there
    re-raises (a panel without identity/commands/menu is not worth rendering); the OPTIONAL trio (webhook / Stars /
    DB) each degrade to ``None`` / ``False`` and log, so one failing endpoint (e.g. Stars not enabled) never blanks
    the whole panel or fails the whole gather.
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


def _context(bot: Bot, admin_id: int, signals: PanelData) -> PanelContext:
    """Build the :class:`PanelContext` every section receives from the ONE shared :func:`_gather`."""
    return PanelContext(bot=bot, admin_id=admin_id, locale=current_locale.get(), signals=signals)


# ─────────────────────────────── shared warning + health logic (dashboard roll-up + overview) ───────────────


def _menu_type(signals: PanelData) -> str:
    """The menu-button type as its clean Bot-API string (``web_app`` / ``commands`` / ``default``).

    ``get_chat_menu_button`` returns a ``MenuButton`` whose ``.type`` is a ``MenuButtonType`` StrEnum; ``str(enum)``
    would print the ugly ``MenuButtonType.WEB_APP`` repr, so we take ``.value`` when present. Robust to a plain
    string too. This is the REAL type — the warning comparison stays on it, not a display label. Shared with the
    overview section (which renders the friendly label + the raw token).
    """
    raw = getattr(signals["menu"], "type", "?")
    return getattr(raw, "value", raw)


def warnings_lines(signals: PanelData) -> list[str]:
    """Actionable ⚠️ hints for the gaps an admin should close (empty commands, non-web-app menu button).

    Shown on the dashboard (so nothing regresses from the old flat panel) AND reused by the overview section. Public
    (no leading underscore) because it is a shared roll-up primitive the dashboard + a section both call.
    """
    out: list[str] = []
    if not signals["commands"]:
        out.append(t("getme.warn.no_commands"))
    if _menu_type(signals) != "web_app":
        out.append(t("getme.warn.menu_not_webapp"))
    return out


def health_verdict(signals: PanelData) -> str:
    """A single rolled-up ✅/⚠️/❌ health line for the dashboard header (detail lives in sections).

    ❌ (unhealthy) when the DB probe failed — the one hard dependency. Else ⚠️ with a count when there are actionable
    warnings (empty commands / non-web-app menu). Else ✅ healthy. Keeps the dashboard scannable: the verdict tells
    the admin whether to dig into a section at all.
    """
    if not signals["db_ok"]:
        return t("getme.dash.health_error")
    # Factor the MTProto call-plane so the dashboard never claims "healthy" while play/forward/entitlement are dead
    # (the "panel lies green" trap). ``telegram_status()`` is a cheap, synchronous, in-memory, never-raising snapshot
    # (same source the Diagnostika section uses); "degraded" = token set but no pool client connected.
    try:
        from ...telegram import telegram_status

        if telegram_status().get("status") == "degraded":
            return t("getme.dash.health_callplane")
    except Exception:  # noqa: BLE001 — a status-probe hiccup must never break the dashboard header
        pass
    warns = warnings_lines(signals)
    if warns:
        return t("getme.dash.health_warn", count=len(warns))
    return t("getme.dash.health_ok")


# ─────────────────────────────── dashboard rendering ───────────────────────────────


def _dashboard_text(signals: PanelData) -> str:
    """Assemble the dashboard body: header + identity + rolled-up health verdict + the actionable warnings.

    Author markup-dialect (``**bold**`` / `` `code` `` / emoji glyphs); the send boundary (``_HtmlMarkupBot``)
    brands emoji + converts markup. Interpolated identity values (username, first_name) are ``md_escape``'d; the id
    is a trusted integer. The compact roll-up replaces the old flat dump as the entry screen — the detail (raw flags,
    health block, capabilities) moves into the overview section, reachable via the nav grid.
    """
    me = signals["me"]
    # Guard the identity line: when the username is empty, omit the bare "@ · " mention (an empty ``@`` looks broken)
    # and show just the id; the name line stays below regardless.
    if me.username:
        identity = f"@{md_escape(me.username)} · `{me.id}`\n{md_escape(me.first_name or '')}"
    else:
        identity = f"`{me.id}`\n{md_escape(me.first_name or '')}"

    blocks: list[list[str]] = [
        [t("getme.dash.title")],
        [identity],
        [health_verdict(signals)],
    ]
    warnings = warnings_lines(signals)
    if warnings:
        blocks.append(warnings)
    return "\n\n".join("\n".join(block) for block in blocks)


def _dashboard_keyboard(signals: PanelData) -> InlineKeyboardMarkup:
    """The navigation keyboard: one button per registered section (2-column grid, by ``order``) + refresh/copy row.

    Built DYNAMICALLY from :data:`SECTIONS` (``ordered_sections()``), so registering a new section file adds its
    nav button with no edit here. Each button is ``icon + localized title`` → ``getme:nav:<id>``; the leading emoji
    is branded to an ``icon_custom_emoji_id`` at the send boundary. The bottom row is 🔄 refresh (re-runs the shared
    gather, edits in place) + 📎 copy id (a ``CopyTextButton``, no handler needed).
    """
    kb = InlineKeyboardBuilder()
    for section in ordered_sections():
        kb.button(
            text=f"{section.icon} {t(section.title_key)}",
            callback_data=f"{_CB_NAV_PREFIX}{section.id}",
        )
    kb.adjust(2)  # tidy 2-column grid for the section buttons
    kb.row(
        InlineKeyboardButton(text=t("getme.btn.refresh"), callback_data=_CB_REFRESH),
        InlineKeyboardButton(text=t("getme.btn.copy_id"), copy_text=CopyTextButton(text=str(signals["me"].id))),
    )
    return kb.as_markup()


# ─────────────────────────────── section rendering (sub-panel) ───────────────────────────────


async def _section_keyboard(section: Section, ctx: PanelContext) -> InlineKeyboardMarkup:
    """The section's own action buttons (if any) + the ⬅️ back-to-dashboard row the shell always appends.

    A section returns ``None`` (read-only) or its action markup; the shell adds ⬅️ back → ``getme:nav:home`` so a
    section never hand-rolls navigation. The back row is appended as a NEW row below the section's own rows.
    """
    kb = InlineKeyboardBuilder()
    own = await section.keyboard(ctx)
    if own is not None:
        for row in own.inline_keyboard:
            kb.row(*row)
    kb.row(InlineKeyboardButton(text=t("getme.btn.back"), callback_data=_CB_NAV_HOME))
    return kb.as_markup()


async def _render_section(section: Section, ctx: PanelContext) -> tuple[str, InlineKeyboardMarkup]:
    """Render a section's sub-panel: a title header + the section's ``render`` body, and its keyboard + back row."""
    body = await section.render(ctx)
    text = f"{section.icon} **{t(section.title_key)}**\n\n{body}"
    return text, await _section_keyboard(section, ctx)


# ─────────────────────────────── shared mutation helpers (reused by the config section) ───────────────────────


async def apply_commands(bot: Bot) -> int:
    """Register the managed command set per-language (uz/ru/en/kk) CONCURRENTLY — fixes the "0 commands" gap.

    Each language gets its own localized descriptions via ``set_my_commands(language_code=…)``; ``ordered_locales()``
    keeps this in lock-step with whichever locales ship. The command NAMES stay literal. Scoped to all private chats
    (the funnel is DM-only). The per-locale writes are independent, so they run in parallel via ``asyncio.gather``.
    Returns the number of managed commands (per locale) for the caller's audit-log line. Public: the config section
    calls it from its ``getme:sec:config:setcmds`` action.
    """

    async def _set_for(locale: str) -> None:
        commands = [
            BotCommand(command=name, description=t(desc_key, locale=locale)) for name, desc_key in _MANAGED_COMMANDS
        ]
        await bot.set_my_commands(commands, scope=BotCommandScopeAllPrivateChats(), language_code=locale)

    await asyncio.gather(*(_set_for(locale) for locale in ordered_locales()))
    return len(_MANAGED_COMMANDS)


async def apply_menu(bot: Bot, admin_id: int) -> bool:
    """Set the Mini-App menu button to a WebApp when ``web_base_url`` is https, else reset to default.

    Scoped to the acting admin's chat (``chat_id=admin_id``), NOT the global default. Bug 2: a GLOBAL-default
    ``setChatMenuButton(MenuButtonWebApp)`` does not round-trip through ``getChatMenuButton`` (with no chat_id) — the
    server reports it back as the built-in ``commands`` fallback. Scoping the SET to the admin's chat (matched by the
    scoped READ in :func:`_gather`) is symmetric AND lets the admin see the Mini App button in their own chat.
    Returns True when a WebApp menu was set, False when it fell back to default (caller toasts accordingly). Public:
    the config section calls it from its ``getme:sec:config:setmenu`` action.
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


# ─────────────────────────────── crash-guard + in-place edit (shared by nav + section callbacks) ───────────────


# A no-change refresh is BENIGN — the panel is already current; swallow it and let the caller toast normally.
_EDIT_NOT_MODIFIED = "message is not modified"
# The panel message is gone / uneditable (deleted server-side, or too old to edit) — degrade to a "re-run /getme"
# toast instead of re-raising. Same treatment an InaccessibleMessage / None gets.
_EDIT_STALE_ERRORS: tuple[str, ...] = (
    "message to edit not found",  # the panel message was deleted server-side
    "message can't be edited",  # too old / not editable by the bot anymore
)


async def _edit_in_place(callback: CallbackQuery, text: str, reply_markup: InlineKeyboardMarkup) -> bool:
    """EDIT the panel message in place with ``text`` + ``reply_markup``, guarding a stale / inaccessible panel.

    Returns True when the panel is current (edited, or an unchanged no-op), False when it was too old / gone and the
    admin was toasted to re-run ``/getme``. This is the ONE crash-guard every nav + section callback funnels through
    (defence in depth): ``callback.message`` can be an ``InaccessibleMessage`` (no ``edit_text`` → ``AttributeError``)
    or ``None`` on a panel older than 48h; guarding on :class:`Message` first turns that into a stale toast.
    "message to edit not found" / "message can't be edited" degrade to the same toast; "message is not modified" is a
    benign no-op; any other ``TelegramBadRequest`` re-raises.
    """
    message = callback.message
    if not isinstance(message, Message):
        # InaccessibleMessage (panel older than 48h) or None — no editable message to update.
        await callback.answer(t("getme.toast.stale"), show_alert=True)
        return False
    try:
        # Disable link previews on the edit too (parity with the initial send): section bodies legitimately contain
        # URLs (diagnostics drift line, config deep-links) that would otherwise pop an unwanted web-page preview card.
        await message.edit_text(
            text, reply_markup=reply_markup, link_preview_options=LinkPreviewOptions(is_disabled=True)
        )
    except TelegramBadRequest as exc:
        detail = str(exc).lower()
        if _EDIT_NOT_MODIFIED in detail:
            return True  # benign no-op — panel already current; caller's success toast still fires
        if any(needle in detail for needle in _EDIT_STALE_ERRORS):
            await callback.answer(t("getme.toast.stale"), show_alert=True)
            return False
        raise
    return True


async def render_dashboard_edit(callback: CallbackQuery) -> bool:
    """Re-run the shared gather (scoped to the acting admin's chat) and edit the panel back to the DASHBOARD.

    The shared entry point for 🔄 refresh, ⬅️ back-to-home, and a section action that wants to return to the
    dashboard. Returns True when current, False when stale (already toasted). Public so a section's action callback
    can bounce the admin back to the dashboard after a mutation if it chooses.
    """
    bot = callback.bot
    assert bot is not None  # always bound while a handler is running
    signals = await _gather(bot, callback.from_user.id)
    return await _edit_in_place(callback, _dashboard_text(signals), _dashboard_keyboard(signals))


async def render_section_edit(callback: CallbackQuery, section: Section) -> bool:
    """Re-run the shared gather and edit the panel to ``section``'s sub-panel in place.

    The shared entry point for ``getme:nav:<id>`` AND a section action that re-renders itself after a mutation (e.g.
    the config section after setcmds/setmenu). Returns True when current, False when stale (already toasted). Public
    so a section's own callbacks reuse the exact crash-guard + shared-gather path.
    """
    bot = callback.bot
    assert bot is not None  # always bound while a handler is running
    signals = await _gather(bot, callback.from_user.id)
    ctx = _context(bot, callback.from_user.id, signals)
    text, markup = await _render_section(section, ctx)
    return await _edit_in_place(callback, text, markup)


# ─────────────────────────────── audit-log helper (reused by every mutation) ───────────────────────────────


def audit(admin_id: int, action: str, **fields: object) -> None:
    """Emit a forensic audit line for an admin mutation: acting admin id + action + the changed fields.

    Every console mutation (setcmds/setmenu now; more in Phase 2) calls this so the trail is uniform and greppable.
    Example: ``audit(admin_id, "setmenu", menu="web_app")`` → ``getme audit: admin=777 setmenu menu=web_app``.
    """
    detail = " ".join(f"{k}={v}" for k, v in fields.items())
    logger.info("getme audit: admin=%s %s %s", admin_id, action, detail)


# ─────────────────────────────── handlers ───────────────────────────────


async def _ack_reaction(message: Message, bot: Bot) -> None:
    """Set a subtle 👀 "acknowledged" reaction on the admin's /getme message (Bot API 7.0).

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
    """Admin-only: the interactive console DASHBOARD. Initial send carries the 🎉 message effect + 👀 reaction."""
    assert message.from_user is not None  # router's PRIVATE-chat filter guarantees from_user is set
    if not is_bot_admin(message.from_user.id):
        # Fail-closed: unset admin list or a non-admin caller is denied. A brief notice (not silent) so the admin
        # who set it up knows the command exists but their id is not in BOT_ADMIN_IDS.
        await message.answer(t("admin.denied"))
        return

    bot = message.bot  # always bound while a handler is running; narrowed for the typed Bot API calls
    assert bot is not None
    signals = await _gather(bot, message.from_user.id)
    await message.answer(
        _dashboard_text(signals),
        reply_markup=_dashboard_keyboard(signals),
        message_effect_id=_MESSAGE_EFFECT_CELEBRATE,  # private chat only; ignored on edits (nav/refresh have none)
        # Defensively disable any link preview — a section can carry a URL (webhook / web_app), and a stray preview
        # card would clutter it.
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )
    # A subtle 👀 receipt on the admin's command message (best-effort, never breaks the command).
    await _ack_reaction(message, bot)


@router.callback_query(F.data == _CB_REFRESH)
async def getme_refresh(callback: CallbackQuery) -> None:
    """🔄 Refresh: re-run the shared gather and edit the DASHBOARD in place. Admin-gated (fail-closed)."""
    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    if await render_dashboard_edit(callback):  # False ⇒ stale panel, already toasted "re-run /getme"
        await callback.answer(t("getme.toast.refreshed"))


@router.callback_query(F.data.startswith(_CB_NAV_PREFIX))
async def getme_navigate(callback: CallbackQuery) -> None:
    """Navigate: ``getme:nav:home`` → the dashboard, ``getme:nav:<id>`` → that section. Admin-gated (fail-closed).

    The single nav router: it re-checks ``is_bot_admin`` (a stale keyboard on a demoted admin does nothing), resolves
    the section id from the callback token, and edits the panel in place. An unknown/removed section id degrades to a
    stale toast rather than a crash (a keyboard cached before a section was removed).
    """
    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    assert callback.data is not None  # the F.data.startswith filter guarantees it
    target = callback.data.removeprefix(_CB_NAV_PREFIX)
    if target == "home":
        if await render_dashboard_edit(callback):
            await callback.answer()
        return
    section = SECTIONS.get(target)
    if section is None:  # a nav button for a section that no longer exists (keyboard cached pre-removal)
        await callback.answer(t("getme.toast.stale"), show_alert=True)
        return
    if await render_section_edit(callback, section):
        await callback.answer()
