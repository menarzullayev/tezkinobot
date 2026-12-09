"""The chats a viewer must join (configured channel plus sold slots), via a slot port."""

from __future__ import annotations
import logging
from collections.abc import Sequence
from typing import Protocol

from app.config import get_settings
from app.modules.access_entitlement.domain.gate_slots import GateChannel


logger = logging.getLogger("tezkino.gate_slots")


# Used when ENTITLEMENT_CHANNEL_URL is empty, so the configured channel always has a link (bot and site alike).
DEFAULT_OWN_CHANNEL_URL = "https://t.me/tezkinotop"


# Shown when the link does not reveal a public @name (an invite link, or a non-Telegram URL). Never empty.
OWN_CHANNEL_FALLBACK_TITLE = "Kanal"


def own_channel_link() -> tuple[str, str]:
    """(title, url) of the configured channel. The title is its public @name when the URL has one."""
    url = get_settings().entitlement_channel_url or DEFAULT_OWN_CHANNEL_URL
    name = url.rstrip("/").rsplit("/", 1)[-1]
    public = url.startswith(("https://t.me/", "http://t.me/")) and name and not name.startswith(("+", "joinchat"))
    return (f"@{name}" if public else OWN_CHANNEL_FALLBACK_TITLE), url


class SlotSource(Protocol):
    """Port: the slot channels a viewer must join. The infrastructure supplies it from the database."""

    async def slots_for(self, telegram_id: int | None) -> Sequence[GateChannel]: ...


async def required_gate_channels(slots: SlotSource, telegram_id: int | None) -> list[GateChannel]:
    """Every chat this viewer must join, in order: the configured channel first, then their sold slots.

    The single source of the rule for the bot and the site. The configured channel is included only when
    ENTITLEMENT_CHANNEL_ID is set (0 means not configured). A slot on the same chat is not repeated; the slot's
    title and invite link are kept. If the slot lookup fails the viewer is asked for the configured channel only.
    """
    settings = get_settings()
    own_id = settings.entitlement_channel_id
    channels: list[GateChannel] = []
    if own_id:
        title, url = own_channel_link()
        channels.append(GateChannel(chat_id=own_id, title=title, url=url))
    try:
        slot_channels = await slots.slots_for(telegram_id)
    except Exception:
        logger.warning("gate slot lookup failed; requiring the configured channel only", exc_info=True)
        return channels
    for slot in slot_channels:
        if any(c.chat_id == slot.chat_id for c in channels):
            channels = [slot if c.chat_id == slot.chat_id else c for c in channels]
        else:
            channels.append(slot)
    return channels
