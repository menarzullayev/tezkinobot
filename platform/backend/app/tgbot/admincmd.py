"""Admin bot commands (aiogram) — currently ``/getme``: a live self-introspection of the bot's capabilities.

Gated on ``settings.bot_admin_ids`` (BOT_ADMIN_IDS). Empty ⇒ FAIL-CLOSED: no bot admins, so the command is denied
for everyone (mirrors the admin_token fail-closed API gate). The report is built from the live aiogram ``Bot``
(``get_me`` / ``get_my_commands`` / ``get_chat_menu_button``), so it always reflects the bot's real current config.
"""

import logging

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command
from aiogram.types import Message

from ..config import get_settings
from .i18n import t

settings = get_settings()
logger = logging.getLogger("tezkino.tgbot.admin")

router = Router(name="admincmd")
# Private-chat only (parity with the funnel/File-Manager routers — the bot is a DM funnel; an admin runs /getme
# from their DM). Also guarantees ``from_user`` is set.
router.message.filter(F.chat.type == ChatType.PRIVATE)

# The five getMe capability flags, in a stable display order. Raw Bot-API field names (technical, not localized) +
# a ✅/❌ from the live value — an admin reads these as the exact API surface.
_CAP_FLAGS = (
    "can_join_groups",
    "can_read_all_group_messages",
    "supports_inline_queries",
    "can_connect_to_business",
    "has_main_web_app",
)


def is_bot_admin(telegram_id: int) -> bool:
    """True iff ``telegram_id`` is a configured bot admin. Empty admin list ⇒ nobody (fail-closed)."""
    return telegram_id in settings.bot_admin_ids


@router.message(Command("getme"))
async def getme_command(message: Message) -> None:
    """Admin-only: show what the bot can do — live getMe capability flags + command count + menu-button type."""
    if not is_bot_admin(message.from_user.id):
        # Fail-closed: unset admin list or a non-admin caller is denied. A brief notice (not silent) so the admin
        # who set it up knows the command exists but their id is not in BOT_ADMIN_IDS.
        await message.answer(t("admin.denied"))
        return

    bot = message.bot
    me = await bot.get_me()
    commands = await bot.get_my_commands()
    menu = await bot.get_chat_menu_button()

    lines = [
        t("getme.title"),
        "",
        f"@{me.username} · `{me.id}`\n{me.first_name}",
        "",
        t("getme.capabilities"),
    ]
    for flag in _CAP_FLAGS:
        mark = "✅" if getattr(me, flag, False) else "❌"
        lines.append(f"{mark} `{flag}`")
    lines += [
        "",
        t("getme.commands", count=len(commands)),
        t("getme.menu_button", menu=getattr(menu, "type", "?")),
    ]
    await message.answer("\n".join(lines))
