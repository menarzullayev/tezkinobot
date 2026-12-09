"""Gate inventory: which partner channels this viewer must join, and what they earned (ADR-023 #5/#10).

ADR-023 made the gate revenue inventory. Two rules shape everything here.

**Exposure is capped at three (#10).** Inventory can grow without limit; what a single viewer sees cannot.
Past three the gate stops being a step and becomes a wall — and then conversion collapses for EVERY partner
at once, so the cap protects the thing being sold, not just the viewer.

**The assignment must be stable per viewer.** Rotation and verification are the same question asked twice: a
viewer is shown three channels, leaves, joins them, comes back — and the check has to ask about the SAME
three. Storing that assignment would mean a row per viewer per gate view; deriving it from the viewer's own
id costs nothing and cannot drift. The offset spreads viewers evenly across the inventory, which is exactly
the fairness partners are paying for.

`joins_count` is the billable figure. ADR-023 recommends settling on ACTUAL joins (CPA): premium viewers skip
the gate entirely, so on a flat fee partners would quietly lose reach as premium adoption grows, while on CPA
a skipped viewer simply does not bill.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.infrastructure.models import GateSlot, GateSlotJoin
from app.time_utils import utcnow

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


# Hard ceiling on what one viewer is asked to join from the sold inventory (ADR-023 #10). The configured
# channel is not part of the inventory and is added on top of it.
MAX_VISIBLE = 3


@dataclass(frozen=True)
class GateChannel:
    """One chat a viewer must be a member of before the film is released (bot and site use the same list)."""

    chat_id: int
    title: str
    url: str
    is_slot: bool = False


async def active_slots(db: AsyncSession) -> list[GateSlot]:
    """Every slot currently eligible for display, in a stable order.

    Ordered by priority then id so the sequence is identical in every process — the per-viewer offset below
    is only meaningful against a deterministic base list.
    """
    now = utcnow()
    stmt = (
        select(GateSlot)
        .where(
            GateSlot.is_active.is_(True),
            or_(GateSlot.expires_at.is_(None), GateSlot.expires_at > now),
        )
        .order_by(GateSlot.priority.desc(), GateSlot.id)
    )
    return list((await db.execute(stmt)).scalars().all())


def assign(slots: Sequence[GateSlot], telegram_id: int, limit: int = MAX_VISIBLE) -> list[GateSlot]:
    """The slots THIS viewer is asked to join — deterministic, so the check can reproduce it.

    Pure function on purpose: the gate renders the list and the membership check re-derives it, and those two
    run in different requests. Anything stored between them could disagree; arithmetic cannot.
    """
    if not slots:
        return []
    if len(slots) <= limit:
        return list(slots)
    offset = telegram_id % len(slots)
    return [slots[(offset + i) % len(slots)] for i in range(limit)]


async def slots_for_viewer(db: AsyncSession, telegram_id: int | None, limit: int = MAX_VISIBLE) -> list[GateSlot]:
    """Convenience wrapper: load the active inventory and assign this viewer's share.

    An anonymous viewer (no telegram_id) gets the first `limit` slots — there is no id to rotate on, and
    showing nothing would hide the gate entirely.
    """
    slots = await active_slots(db)
    if telegram_id is None:
        return list(slots[:limit])
    return assign(slots, telegram_id, limit)


async def required_gate_channels(db: AsyncSession, telegram_id: int | None) -> list[GateChannel]:
    """Every chat this viewer must join, in order: the configured channel first, then their sold slots.

    The single source of the rule for the bot (`film_delivery`, `gate_watch`) and the site (`public_stream`):
    they must answer the same question for the same viewer. The configured channel is included only when
    ENTITLEMENT_CHANNEL_ID is set (0 means not configured). A slot on the same chat is not repeated; the slot's
    title and invite link are kept. If the slot lookup fails the viewer is asked for the configured channel only,
    which is what the gate did before partner slots existed.
    """
    settings = get_settings()
    own_id = settings.entitlement_channel_id
    channels: list[GateChannel] = []
    if own_id:
        title, url = own_channel_link()
        channels.append(GateChannel(chat_id=own_id, title=title, url=url))
    try:
        slots = await slots_for_viewer(db, telegram_id)
    except Exception:
        logger.warning("gate slot lookup failed; requiring the configured channel only", exc_info=True)
        return channels
    for slot in slots:
        slot_channel = GateChannel(chat_id=slot.chat_id, title=slot.title, url=slot.invite_url, is_slot=True)
        if any(c.chat_id == slot.chat_id for c in channels):
            channels = [slot_channel if c.chat_id == slot.chat_id else c for c in channels]
        else:
            channels.append(slot_channel)
    return channels


async def record_join(db: AsyncSession, chat_id: int, telegram_id: int) -> bool:
    """Record that THIS viewer joined this slot. Returns True if it is a slot AND this is their first join.

    Billing is per PERSON, not per event. Telegram emits `chat_member` on every leave/rejoin, so counting
    events would let one viewer invoice a partner arbitrarily many times — the unique (chat_id, telegram_id)
    row is the invoice rule and the database enforces it.

    The counter is still incremented atomically (never read-modify-write) so concurrent first-joins from
    different viewers cannot lose each other. The IntegrityError branch is the normal repeat path, not an
    error: it means "already billed", which is the correct outcome.
    """
    slot = (await db.execute(select(GateSlot).where(GateSlot.chat_id == chat_id))).scalar_one_or_none()
    if slot is None:
        return False  # a chat we administer that nobody bought — not billable

    try:
        async with db.begin_nested():  # SAVEPOINT: a duplicate must not poison the caller's session
            db.add(GateSlotJoin(chat_id=chat_id, telegram_id=telegram_id))
    except IntegrityError:
        await db.rollback()
        return False  # this viewer already counted for this slot

    await db.execute(update(GateSlot).where(GateSlot.chat_id == chat_id).values(joins_count=GateSlot.joins_count + 1))
    await db.commit()
    logger.info("gate slot credited a NEW joiner: chat_id=%s telegram_id=%s", chat_id, telegram_id)
    return True


async def joined_chat_ids(db: AsyncSession, telegram_id: int) -> set[int]:
    """Every sold slot this viewer has joined, from our own records.

    Used to tell "joined one of three" from "joined all three" without spending a `get_chat_member` per slot
    on a path that is not the gate. The gate itself remains the only authority on access — this only decides
    whether it is worth telling the viewer their film is ready.
    """
    rows = await db.execute(select(GateSlotJoin.chat_id).where(GateSlotJoin.telegram_id == telegram_id))
    return {int(r) for r in rows.scalars().all()}
