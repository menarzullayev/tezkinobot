"""aiogram funnel Router — the Instagram/TikTok → bot → access → watch entry layer.

Handlers: /start (login-code claim + promo deep-link), /promo, /help, /web, /login, /logout_all, plus an auth
allow-list middleware and the funnel callbacks (logout confirm/cancel, web-link fallback).

Business logic is imported from ``app.bot_common`` — this module only maps it onto the aiogram surface
(Message / CallbackQuery / inline keyboards). No promo/entitlement/DB rules live here (ADR-003).
"""

import logging
import secrets
import string
from datetime import timedelta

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

from ..auth_session import bump_auth_version
from ..bot_common import (
    build_web_auth_url,
    get_or_create_user,
    mint_web_login_token,
    redeem_promo,
)
from ..config import get_settings
from ..database import async_session
from ..models import LoginCode, User
from ..time_utils import utcnow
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

    async def __call__(self, handler, event: TelegramObject, data: dict):
        auth_users = settings.auth_users
        if not auth_users:
            return await handler(event, data)

        user = data.get("event_from_user")
        if user is not None and user.id in auth_users:
            return await handler(event, data)

        # Unauthorized. Polite reject only for /start; otherwise drop.
        if isinstance(event, Message) and event.text and event.text.startswith("/start"):
            uid = user.id if user is not None else "?"
            await event.answer(
                "🚫 **Access Restricted**\n\n"
                "Sorry, this bot is limited to authorized users only.\n"
                f"Your Telegram ID: `{uid}`"
            )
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
    await get_or_create_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
        message.from_user.last_name,
    )

    code_input = (command.args or "").strip().upper()
    if not code_input:
        return await start_plain(message)

    # A code is a LOGIN code iff a row exists in login_codes; otherwise it's a promo code.
    async with async_session() as db:
        result = await db.execute(select(LoginCode).where(LoginCode.code == code_input))
        login_code = result.scalar_one_or_none()

        if login_code:
            if login_code.expires_at > utcnow() and not login_code.telegram_id:
                login_code.telegram_id = message.from_user.id
                await db.commit()
                await message.answer(
                    "✅ **Success!**\nYou have successfully logged in on your device.\nYou can now enjoy watching! 🍿"
                )
                return
            if login_code.telegram_id:
                await message.answer("⚠️ This code has already been used.")
                return
            await message.answer("❌ This code has expired.")
            return

    # Not a login code → treat as a promo code.
    await _dispatch_promo(message, code_input)


@router.message(CommandStart(deep_link=False))
async def start_plain(message: Message) -> None:
    """/start with no payload — welcome + Mini-App entry."""
    await get_or_create_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
        message.from_user.last_name,
    )

    kb = InlineKeyboardBuilder()
    kb.row(await _web_app_button(message.from_user.id, "🌐 Mening kutubxonam"))
    kb.row(
        InlineKeyboardButton(text="📁 My Files", callback_data="show_files"),
        InlineKeyboardButton(text="📂 My Folders", callback_data="back_folders"),
    )
    await message.answer(
        "📺 **Welcome to Tezkino!**\n\n"
        "Your personal media library — Mening kutubxonam.\n"
        "Upload here, stream on web & TV. Public films live on Kinoteatr.\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🚀 **QUICK START**\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "1️⃣ Send any media file to upload\n"
        "2️⃣ Use /web to open your library\n"
        "3️⃣ Use /login on your Tezkino TV app\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "📝 **COMMANDS**\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "/myfiles - Your files with IDs\n"
        "/file `<id>` - Manage a file\n"
        "/folders - Browse folders\n"
        "/newfolder `<name>` - New folder\n"
        "/help - Full help guide\n\n"
        "💡 After uploading, you'll get the **File ID**\n"
        "Use `/file <id>` to rename, move, or delete.",
        reply_markup=kb.as_markup(),
    )


async def _dispatch_promo(message: Message, code_input: str) -> None:
    """Redeem a promo code and route the user to the Mini-App (funnel entry, ADR-010 §18.1)."""
    outcome = await redeem_promo(code_input, user_ref=message.from_user.id)
    if outcome.ok:
        kb = InlineKeyboardBuilder()
        kb.row(await _web_app_button(message.from_user.id, "🎬 Tomosha qilish"))
        await message.answer(outcome.message, reply_markup=kb.as_markup())
    else:
        await message.answer(outcome.message)


# ─────────────────────────────── /promo ───────────────────────────────


@router.message(Command("promo"))
async def promo_command(message: Message, command: CommandObject) -> None:
    """/promo <code> — unambiguous funnel entry that can't hijack login/file handlers."""
    await get_or_create_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
        message.from_user.last_name,
    )
    code_input = (command.args or "").strip().upper()
    if not code_input:
        await message.answer("Foydalanish: /promo <kod>")
        return
    await _dispatch_promo(message, code_input)


# ─────────────────────────────── /help ───────────────────────────────


@router.message(Command("help"))
async def help_command(message: Message) -> None:
    """Full help guide."""
    await message.answer(
        "📖 **Tezkino Help**\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "📤 **UPLOADING FILES**\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Simply send any video, audio, image or document to me.\n"
        "I'll save it to your library for streaming.\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "📋 **COMMANDS**\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "**General:**\n"
        "• /start - Welcome message\n"
        "• /help - This help message\n"
        "• /web - Get authenticated web link\n"
        "• /login - Get/verify login code for TV\n"
        "• /logout_all - Invalidate all active sessions\n\n"
        "**File Management:**\n"
        "• /myfiles - List your recent files with IDs\n"
        "• /file `<id>` - Manage a specific file\n"
        "  ↳ Rename, Move, Delete, Open Web\n\n"
        "**Folder Management:**\n"
        "• /folders - Browse all folders\n"
        "• /newfolder `<name>` - Create a folder\n"
        "• /deletefolder `<name>` - Delete a folder\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🎛 **INTERACTIVE ACTIONS**\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "When you tap buttons, I'll ask for input:\n"
        "• **Rename** - Send new name (60s timeout)\n"
        "• **Create Folder** - Send folder name\n"
        "• **Delete** - Tap confirm or cancel\n"
        "• **Move** - Select destination folder\n\n"
        "💡 Send /cancel to abort any action\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "📁 **SUPPORTED FILES**\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "• 🎬 Videos: MP4, MKV, AVI, MOV, WEBM\n"
        "• 🎵 Audio: MP3, FLAC, AAC, OGG, WAV\n"
        "• 🖼 Images: JPG, PNG, GIF, WEBP\n"
        "• 📄 Documents: PDF, TXT, DOCX, etc.\n"
        "• ⚠️ Max size: 2GB per file\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "📺 **TV & WEB STREAMING**\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "• Use /web to get a secure link\n"
        "• Use /login on TV app to connect\n"
        "• Watch progress syncs across devices\n"
    )


# ─────────────────────────────── /web ───────────────────────────────


@router.message(Command("web"))
async def web_command(message: Message) -> None:
    """Authenticated web/mini-app link."""
    await get_or_create_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
        message.from_user.last_name,
    )
    web_url = await build_web_auth_url(message.from_user.id)
    await message.answer(
        "🌐 **Web Interface**\n\n"
        "Click the link below to access your files:\n"
        f"👉 {md_escape(web_url)}\n\n"
        "__(Link expires in 15 minutes)__"
    )


# ─────────────────────────────── /login ───────────────────────────────


@router.message(Command("login"))
async def login_command(message: Message, command: CommandObject) -> None:
    """/login <CODE> links a TV/Web session; bare /login generates a code to enter on the device."""
    await get_or_create_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
        message.from_user.last_name,
    )

    code_arg = (command.args or "").strip()
    if code_arg:
        code_input = code_arg.upper()
        async with async_session() as db:
            result = await db.execute(select(LoginCode).where(LoginCode.code == code_input))
            login_code = result.scalar_one_or_none()

            if not login_code:
                await message.answer("❌ **Invalid code.**\nPlease check the code displayed on your TV.")
                return
            if login_code.expires_at < utcnow():
                await message.answer("❌ **Code expired.**\nPlease generate a new one on your TV.")
                return
            if login_code.telegram_id:
                await message.answer("❌ **Code already used.**")
                return

            login_code.telegram_id = message.from_user.id
            await db.commit()
            await message.answer(
                "✅ **Success!**\n"
                "You have successfully logged in on your TV.\n"
                "You can now put your phone away and enjoy watching! 🍿"
            )
        return

    # Generate a fresh code (SEC3: cryptographically strong, 8-char keyspace).
    alphabet = string.ascii_uppercase + string.digits
    code = "".join(secrets.choice(alphabet) for _ in range(8))
    async with async_session() as db:
        db.add(
            LoginCode(
                code=code,
                telegram_id=message.from_user.id,
                expires_at=utcnow() + timedelta(minutes=5),
            )
        )
        await db.commit()
    await message.answer(
        f"🔑 **Your Login Code:**\n\n`{code}`\n\nEnter this code on the login screen.\n__(Expires in 5 minutes)__"
    )


# ─────────────────────────────── /logout_all ───────────────────────────────


@router.message(Command("logout_all"))
async def logout_all_command(message: Message) -> None:
    """Ask to confirm a global (all-device) logout."""
    await get_or_create_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
        message.from_user.last_name,
    )
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="✅ Yes, Logout", callback_data="logout_all_confirm"),
        InlineKeyboardButton(text="❌ Cancel", callback_data="logout_all_cancel"),
    )
    await message.answer(
        "⚠️ **Confirm Global Logout**\n\n"
        "Are you sure you want to log out from **ALL** devices?\n"
        "This will invalidate your session on:\n"
        "• Web App\n"
        "• Android TV\n"
        "• Mobile App",
        reply_markup=kb.as_markup(),
    )


# ─────────────────────────────── funnel callbacks ───────────────────────────────


@router.callback_query(lambda c: c.data == "logout_all_confirm")
async def logout_all_confirm(callback: CallbackQuery) -> None:
    async with async_session() as db:
        result = await db.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = result.scalar_one_or_none()
        if user:
            await bump_auth_version(db, user.telegram_id)
            await db.commit()
            await callback.message.edit_text(
                "✅ **All sessions invalidated!**\n"
                "You have been successfully logged out from all web, TV, and mobile devices."
            )
        else:
            await callback.answer("User not found", show_alert=True)
            return
    await callback.answer()


@router.callback_query(lambda c: c.data == "logout_all_cancel")
async def logout_all_cancel(callback: CallbackQuery) -> None:
    await callback.message.edit_text("❌ **Global logout cancelled.**")
    await callback.answer()


@router.callback_query(lambda c: c.data == "get_web_link")
async def get_web_link(callback: CallbackQuery) -> None:
    """Fallback for old messages — show the link and a Mini-App button."""
    async with async_session() as db:
        token = await mint_web_login_token(db, callback.from_user.id)
    web_url = f"{settings.web_base_url}/auth?token={token}"
    kb = InlineKeyboardBuilder()
    kb.row(await _web_app_button(callback.from_user.id, "🚀 Open Mini App"))
    await callback.message.answer(
        f"🌐 **Web Interface**\n\n"
        f"👉 {md_escape(web_url)}\n\n"
        "__(Link expires in 15 minutes)__\n\n"
        "💡 Tap the button below to open directly:",
        reply_markup=kb.as_markup(),
    )
    await callback.answer()
