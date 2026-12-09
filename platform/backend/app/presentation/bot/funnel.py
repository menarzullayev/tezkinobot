"""aiogram funnel Router — the Instagram/TikTok → bot → access → watch entry layer.

Handlers: /start (login-code claim + promo deep-link), /promo, /help, /web, /login, /logout_all, plus an auth
allow-list middleware and the funnel callbacks (logout confirm/cancel, web-link fallback).

Business logic is imported from ``app.bot_common`` — this module only maps it onto the aiogram surface
(Message / CallbackQuery / inline keyboards). No promo/entitlement/DB rules live here (ADR-003).
"""

import logging
import secrets
import string
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

from aiogram import BaseMiddleware, F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    Message,
    TelegramObject,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.modules.identity_auth.infrastructure.auth_session import bump_auth_version
from app.bot_common import build_web_auth_url, get_or_create_user, mint_web_login_token, redeem_promo, resolve_user
from app.config import get_settings
from app.infrastructure.database import async_session
from app.infrastructure.models import LoginCode, User
from app.modules.access_entitlement.infrastructure.promo import PromoStatus
from app.time_utils import utcnow
from . import onboarding
from .i18n import t
from .keyboards import web_entry_button
from .markup import md_escape

settings = get_settings()
logger = logging.getLogger("tezkino.tgbot.funnel")

router = Router(name="funnel")

# Private-chat only (parity with the former pyrogram ``filters.private``). Without this the bot would process
# commands/uploads from any group member if it were ever added to a group — a new, unintended surface. This
# scoping also guarantees ``from_user`` is set on every routed update (no anonymous group admin / channel post).
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)


# ─────────────────────────────── keyboards ───────────────────────────────


# ``_web_app_button`` delegates to the shared HTTPS-safe helper (Mini-App button in prod, plain URL button
# in dev) so the HTTPS fallback lives in exactly one place. See ``keyboards.web_entry_button``.
_web_app_button = web_entry_button


# ─────────────────────────────── auth allow-list middleware ───────────────────────────────


class AuthMiddleware(BaseMiddleware):
    """Restrict the bot to ``AUTH_USERS`` when that allow-list is configured; open to all when empty.

    Mirrors the former pyrogram ``check_auth`` (group=-2): unauthorized /start gets a polite rejection with the
    user's id; any other unauthorized update is dropped silently (handler is never called).
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        auth_users = settings.auth_users
        if not auth_users:
            return await handler(event, data)

        user = data.get("event_from_user")
        if user is not None and user.id in auth_users:
            return await handler(event, data)

        # Unauthorized. Polite reject only for /start; otherwise drop.
        if isinstance(event, Message) and event.text and event.text.startswith("/start"):
            uid = user.id if user is not None else "?"
            await event.answer(t("auth.restricted", uid=uid))
        elif isinstance(event, CallbackQuery):
            # Dismiss the loading spinner on a dropped callback (otherwise it hangs on the client).
            await event.answer()
        return None  # stop propagation


router.message.middleware(AuthMiddleware())
router.callback_query.middleware(AuthMiddleware())


# ─────────────────────────────── /start ───────────────────────────────


@router.message(CommandStart(deep_link=True))
async def start_deep_link(message: Message, command: CommandObject) -> None:
    """/start <payload> — a login code (claim it) OR a reel→promo funnel code (redeem it)."""
    sender = message.from_user
    if sender is None:
        return
    await get_or_create_user(
        sender.id,
        sender.username,
        sender.first_name,
        sender.last_name,
    )

    code_input = (command.args or "").strip().upper()
    if not code_input:
        await start_plain(message)
        return

    # ADR-022: a deep link NEVER claims a login code. `/auth/generate-code` is unauthenticated, so anyone
    # could mint a code and send `t.me/<bot>?start=CODE` to a victim — one tap used to hand the attacker a
    # session as that victim (device-code phishing). Claiming now requires a TYPED `/login <CODE>` plus an
    # explicit confirmation. We still RECOGNISE login codes here, purely to give an honest instruction
    # instead of a confusing "promo code not found".
    async with async_session() as db:
        result = await db.execute(select(LoginCode).where(LoginCode.code == code_input))
        if result.scalar_one_or_none() is not None:
            await message.answer(t("login.use_login_command"))
            return

    # ADR-024: a reel FILM code via deep link (t.me/<bot>?start=<code>) — resolved with the RAW payload, not
    # the uppercased one, because custom codes preserve case. Tried before promo: it delivers the film and
    # records the platform attribution. Lazy import breaks the funnel↔discovery cycle.
    from .discovery import deliver_film, resolve_film_code

    film = await resolve_film_code((command.args or "").strip())
    if film is not None:
        await deliver_film(message, *film)
        return

    # Not a login code → treat as a promo code (the funnel entry this deep link is actually for).
    await _dispatch_promo(message, code_input)


@router.message(CommandStart(deep_link=False))
async def start_plain(message: Message) -> None:
    """/start with no payload — welcome + Mini-App entry."""
    sender = message.from_user
    if sender is None:
        return
    # ADR-022: three segments. `resolve_user` reports whether THIS call created the row — the only
    # trustworthy first-contact signal (a timestamp cannot tell "first ever" from "first today").
    _user, is_new = await resolve_user(
        sender.id,
        sender.username,
        sender.first_name,
        sender.last_name,
    )

    text, markup = await onboarding.build(sender.id, is_new=is_new, name=sender.first_name)
    await message.answer(text, reply_markup=markup)

    # ADR-023 #14: install the persistent navigation menu. Telegram allows ONE markup per message, so this
    # cannot ride along with the inline CTAs above — and the inline row wins that slot, because the cinema
    # button is the whole point of the screen (#13). The menu is `is_persistent`, so it survives; sending it
    # only on FIRST contact keeps every later /start to a single message.
    if is_new:
        await message.answer(t("start.menu_hint"), reply_markup=onboarding.menu_keyboard())


async def dispatch_promo_code(message: Message, code_input: str) -> bool:
    """Redeem a promo code. Returns True if the string WAS a code (handled), False if it was not one at all.

    The boolean exists for the plain-text path (ADR-023 #9/#15): a code-shaped message that turns out not to
    be a code should fall through to search rather than dead-end on "code not found". A code that IS real but
    spent or expired returns True — the viewer gets that specific answer, because searching instead would hide
    it behind an unrelated result list.
    """
    sender = message.from_user
    if sender is None:
        return False
    outcome = await redeem_promo(code_input, user_ref=sender.id)

    if not outcome.ok and outcome.status in (PromoStatus.NOT_FOUND, PromoStatus.INACTIVE):
        return False  # not a code — the caller decides what else to try

    if outcome.ok:
        kb = InlineKeyboardBuilder()
        kb.row(await _web_app_button(sender.id, t("btn.watch")))
        await message.answer(outcome.message, reply_markup=kb.as_markup())
    else:
        await message.answer(outcome.message)
    return True


async def _dispatch_promo(message: Message, code_input: str) -> None:
    """Explicit code entry (`/promo`, deep link): always answers, including "no such code".

    Distinct from `dispatch_promo_code` on purpose — here the viewer stated they are entering a code, so
    silently searching for it instead would be a worse answer than telling them it is wrong.
    """
    if not await dispatch_promo_code(message, code_input):
        await message.answer(t("promo.not_found"))


# ─────────────────────────────── /promo ───────────────────────────────


@router.message(Command("promo"))
async def promo_command(message: Message, command: CommandObject) -> None:
    """/promo <code> — unambiguous funnel entry that can't hijack login/file handlers."""
    sender = message.from_user
    if sender is None:
        return
    await get_or_create_user(
        sender.id,
        sender.username,
        sender.first_name,
        sender.last_name,
    )
    code_input = (command.args or "").strip().upper()
    if not code_input:
        await message.answer(t("promo.usage"))
        return
    await _dispatch_promo(message, code_input)


# ─────────────────────────────── /help ───────────────────────────────


@router.message(Command("help"))
async def help_command(message: Message) -> None:
    """Full help guide."""
    await message.answer(t("help.guide"))


# ─────────────────────────────── /web ───────────────────────────────


@router.message(Command("web"))
async def web_command(message: Message) -> None:
    """Authenticated web/mini-app link."""
    sender = message.from_user
    if sender is None:
        return
    await get_or_create_user(
        sender.id,
        sender.username,
        sender.first_name,
        sender.last_name,
    )
    web_url = await build_web_auth_url(sender.id)
    await message.answer(t("web.link", url=md_escape(web_url)))


# ─────────────────────────────── /login ───────────────────────────────


@router.message(Command("login"))
async def login_command(message: Message, command: CommandObject) -> None:
    """/login <CODE> links a TV/Web session; bare /login generates a code to enter on the device."""
    sender = message.from_user
    if sender is None:
        return
    await get_or_create_user(
        sender.id,
        sender.username,
        sender.first_name,
        sender.last_name,
    )

    code_arg = (command.args or "").strip()
    if code_arg:
        code_input = code_arg.upper()
        async with async_session() as db:
            result = await db.execute(select(LoginCode).where(LoginCode.code == code_input))
            login_code = result.scalar_one_or_none()

            if not login_code:
                await message.answer(t("login.invalid"))
                return
            if login_code.expires_at < utcnow():
                await message.answer(t("login.expired"))
                return
            if login_code.telegram_id:
                await message.answer(t("login.already_used"))
                return

            # ADR-022: do NOT bind here. Show WHAT is being approved and let the human decide — a
            # confirmation without context is the prompt people click through, which is exactly the
            # failure mode this replaces.
            kb = InlineKeyboardBuilder()
            kb.row(
                InlineKeyboardButton(text=t("btn.login_confirm"), callback_data=f"{_CB_LOGIN_OK}{code_input}"),
                InlineKeyboardButton(text=t("btn.login_cancel"), callback_data=_CB_LOGIN_NO),
            )
            await message.answer(
                t(
                    "login.confirm_prompt",
                    device=md_escape(login_code.device_label or t("login.device_unknown")),
                    ip=md_escape(login_code.request_ip or t("login.device_unknown")),
                ),
                reply_markup=kb.as_markup(),
            )
        return

    # Generate a fresh code (SEC3: cryptographically strong, 8-char keyspace).
    alphabet = string.ascii_uppercase + string.digits
    code = "".join(secrets.choice(alphabet) for _ in range(8))
    async with async_session() as db:
        db.add(
            LoginCode(
                code=code,
                telegram_id=sender.id,
                expires_at=utcnow() + timedelta(minutes=5),
            )
        )
        await db.commit()
    await message.answer(t("login.code_generated", code=code))


# Callback prefixes for the login confirmation (ADR-022).
_CB_LOGIN_OK = "login:ok:"
_CB_LOGIN_NO = "login:no"


@router.callback_query(F.data.startswith(_CB_LOGIN_OK))
async def login_confirm(callback: CallbackQuery) -> None:
    """Bind the code ONLY on explicit confirmation, re-validating everything at confirm time.

    The callback payload is attacker-influenceable, so nothing in it is trusted beyond the code string: the
    row is re-read and re-checked (exists / not expired / not already claimed) before binding. The binding
    uses `callback.from_user.id` — the person who pressed — never anything carried in the payload.
    """
    sender = callback.from_user
    if sender is None:
        return
    code_input = (callback.data or "")[len(_CB_LOGIN_OK) :].strip().upper()
    async with async_session() as db:
        result = await db.execute(select(LoginCode).where(LoginCode.code == code_input))
        login_code = result.scalar_one_or_none()
        if not login_code:
            await callback.answer(t("login.invalid"), show_alert=True)
            return
        if login_code.expires_at < utcnow():
            await callback.answer(t("login.expired"), show_alert=True)
            return
        if login_code.telegram_id:  # claimed while the prompt sat open
            await callback.answer(t("login.already_used"), show_alert=True)
            return
        login_code.telegram_id = sender.id
        await db.commit()
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.edit_text(t("login.success_tv"))


@router.callback_query(F.data == _CB_LOGIN_NO)
async def login_cancel(callback: CallbackQuery) -> None:
    """Decline the sign-in. The code stays unclaimed and simply expires."""
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.edit_text(t("login.declined"))


# ─────────────────────────────── /logout_all ───────────────────────────────


@router.message(Command("logout_all"))
async def logout_all_command(message: Message) -> None:
    """Ask to confirm a global (all-device) logout."""
    sender = message.from_user
    if sender is None:
        return
    await get_or_create_user(
        sender.id,
        sender.username,
        sender.first_name,
        sender.last_name,
    )
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text=t("btn.yes_logout"), callback_data="logout_all_confirm"),
        InlineKeyboardButton(text=t("btn.cancel"), callback_data="logout_all_cancel"),
    )
    await message.answer(t("logout.confirm"), reply_markup=kb.as_markup())


# ─────────────────────────────── funnel callbacks ───────────────────────────────


@router.callback_query(lambda c: c.data == "logout_all_confirm")
async def logout_all_confirm(callback: CallbackQuery) -> None:
    sender = callback.from_user
    if sender is None:
        return
    async with async_session() as db:
        result = await db.execute(select(User).where(User.telegram_id == sender.id))
        user = result.scalar_one_or_none()
        if user:
            await bump_auth_version(db, user.telegram_id)
            await db.commit()
            if isinstance(callback.message, Message):
                await callback.message.edit_text(t("logout.done"))
        else:
            await callback.answer(t("logout.user_not_found"), show_alert=True)
            return
    await callback.answer()


@router.callback_query(lambda c: c.data == "logout_all_cancel")
async def logout_all_cancel(callback: CallbackQuery) -> None:
    if isinstance(callback.message, Message):
        await callback.message.edit_text(t("logout.cancelled"))
    await callback.answer()


@router.callback_query(lambda c: c.data == "get_web_link")
async def get_web_link(callback: CallbackQuery) -> None:
    """Fallback for old messages — show the link and a Mini-App button."""
    sender = callback.from_user
    if sender is None:
        return
    async with async_session() as db:
        token = await mint_web_login_token(db, sender.id)
    web_url = f"{settings.web_base_url}/auth?token={token}"
    kb = InlineKeyboardBuilder()
    kb.row(await _web_app_button(sender.id, t("btn.open_miniapp")))
    if callback.message is not None:
        await callback.message.answer(t("web.link_fallback", url=md_escape(web_url)), reply_markup=kb.as_markup())
    await callback.answer()
