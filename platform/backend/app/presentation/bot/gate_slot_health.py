"""Partner slots that lose the bot's rights are switched off, and the admins are told once (owner decision 0008.125).

A sold slot is a chat the bot must administer to check membership. When the bot is demoted, removed, or the chat is
deleted, every viewer assigned that slot would be stuck at the gate. So the slot is deactivated (`is_active=False`),
which drops it from rotation, and the admins get one message: the chat name and what to do.

Only an EXPLICIT answer from Telegram deactivates a slot: the bot is not an administrator, was kicked, or the chat
does not exist. A network error, a timeout or a FloodWait never does, because the chat may be fine.

Billing rows (`gate_slot_joins`, `joins_count`) are never touched; the admin panel switches the slot back on.
The configured channel (ENTITLEMENT_CHANNEL_ID) is never removed from the gate: its loss only notifies the admins,
and the gate stays fail-closed for viewers until it is fixed.
"""

from __future__ import annotations

import logging

from aiogram import Bot, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import ChatMemberUpdated
from sqlalchemy import select

from app.config import get_settings
from app.infrastructure.database import async_session
from app.infrastructure.models import GateSlot

from .i18n import t

logger = logging.getLogger("tezkino.tgbot.gate_slot_health")
router = Router(name="gate_slot_health")

_ADMIN_STATUSES = frozenset({"administrator", "creator"})
# Telegram texts that mean "the bot has no access to this chat any more", never a transient failure.
_NO_ACCESS_MARKERS = ("chat not found", "not enough rights", "chat_admin_required", "not a member", "kicked")


def _is_explicit_no_access(exc: Exception) -> bool:
    if isinstance(exc, TelegramForbiddenError):
        return True
    return isinstance(exc, TelegramBadRequest) and any(m in str(exc).lower() for m in _NO_ACCESS_MARKERS)


async def bot_has_rights(bot: Bot, chat_id: int) -> bool | None:
    """True when the bot administers the chat, False on an explicit no-access answer, None when undecidable."""
    try:
        member = await bot.get_chat_member(chat_id, bot.id)
    except Exception as exc:
        if _is_explicit_no_access(exc):
            return False
        logger.info("slot rights check undecided for chat %s: %r", chat_id, exc)
        return None
    return member.status in _ADMIN_STATUSES


async def _notify_admins(bot: Bot, text: str) -> None:
    for admin_id in get_settings().bot_admin_ids:
        try:
            await bot.send_message(admin_id, text)
        except Exception:
            logger.warning("could not notify admin %s about a gate slot", admin_id, exc_info=True)


async def _deactivate_slot(chat_id: int) -> GateSlot | None:
    """Switch an active slot off. Returns the slot only when it changed, so the admins hear about it once."""
    async with async_session() as db:
        slot = (await db.execute(select(GateSlot).where(GateSlot.chat_id == chat_id))).scalar_one_or_none()
        if slot is None or not slot.is_active:
            return None
        slot.is_active = False
        await db.commit()
        return slot


async def handle_rights_lost(bot: Bot, chat_id: int) -> None:
    """The bot no longer administers `chat_id`: switch off the slot, or only warn for the configured channel."""
    own = get_settings().entitlement_channel_id
    if own and chat_id == own:
        await _notify_admins(bot, t("gate.own_channel_lost", chat_id=chat_id))
        return
    slot = await _deactivate_slot(chat_id)
    if slot is not None:
        logger.warning("gate slot %s deactivated: bot lost its rights in chat %s", slot.id, chat_id)
        await _notify_admins(bot, t("gate.slot_lost", title=slot.title))


async def check_rights_on_startup(bot: Bot) -> None:
    """Covers the changes made while the bot was offline: one check per active slot (and the configured channel)."""
    own = get_settings().entitlement_channel_id
    async with async_session() as db:
        chat_ids = list((await db.execute(select(GateSlot.chat_id).where(GateSlot.is_active.is_(True)))).scalars())
    if own:
        chat_ids.append(own)
    for chat_id in chat_ids:
        if await bot_has_rights(bot, chat_id) is False:
            await handle_rights_lost(bot, chat_id)


@router.my_chat_member()  # every bot-membership change; the status is checked below
async def on_bot_rights_changed(event: ChatMemberUpdated, bot: Bot) -> None:
    if event.new_chat_member.user.id != bot.id:
        return  # somebody else's membership change in the chat
    if event.new_chat_member.status in _ADMIN_STATUSES:
        return
    await handle_rights_lost(bot, event.chat.id)
