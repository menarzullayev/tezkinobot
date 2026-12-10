"""Sold-slot storage: active inventory, viewer assignment, billing records."""

from __future__ import annotations
import logging
from collections.abc import Sequence
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from app.infrastructure.models import GateSlot, GateSlotJoin
from app.shared.time_utils import utcnow
from app.modules.access_entitlement.domain.gate_slots import GateChannel, MAX_VISIBLE, assign


logger = logging.getLogger(__name__)


async def slot_by_chat_id(db: AsyncSession, chat_id: int) -> GateSlot | None:
    return (await db.execute(select(GateSlot).where(GateSlot.chat_id == chat_id))).scalar_one_or_none()


async def active_slot_chat_ids(db: AsyncSession) -> list[int]:
    return list((await db.execute(select(GateSlot.chat_id).where(GateSlot.is_active.is_(True)))).scalars())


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


async def slots_for_viewer(db: AsyncSession, telegram_id: int | None, limit: int = MAX_VISIBLE) -> list[GateSlot]:
    """Convenience wrapper: load the active inventory and assign this viewer's share.

    An anonymous viewer (no telegram_id) gets the first `limit` slots — there is no id to rotate on, and
    showing nothing would hide the gate entirely.
    """
    slots = await active_slots(db)
    if telegram_id is None:
        return list(slots[:limit])
    return assign(slots, telegram_id, limit)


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


class DbSlotSource:
    """The database adapter for `SlotSource`: the sold slots this viewer is assigned, as join targets."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def slots_for(self, telegram_id: int | None) -> Sequence[GateChannel]:
        slots = await slots_for_viewer(self._db, telegram_id)
        return [GateChannel(chat_id=s.chat_id, title=s.title, url=s.invite_url, is_slot=True) for s in slots]


async def slots_by_priority(db: AsyncSession) -> list[GateSlot]:
    """Every slot, highest priority first (the admin list)."""
    return list((await db.execute(select(GateSlot).order_by(GateSlot.priority.desc(), GateSlot.id))).scalars().all())


async def join_counts_by_chat(db: AsyncSession) -> list[tuple[int, int]]:
    """(chat_id, line items) per slot: the invoice recount over gate_slot_joins."""
    rows = (
        await db.execute(select(GateSlotJoin.chat_id, func.count(GateSlotJoin.id)).group_by(GateSlotJoin.chat_id))
    ).all()
    return [(chat_id, cnt) for chat_id, cnt in rows]


async def slot_by_id(db: AsyncSession, slot_id: int) -> GateSlot | None:
    return (await db.execute(select(GateSlot).where(GateSlot.id == slot_id))).scalar_one_or_none()


async def set_slot_active(db: AsyncSession, slot_id: int, active: bool) -> None:
    """Switch a slot on or off by id. No commit."""
    await db.execute(update(GateSlot).where(GateSlot.id == slot_id).values(is_active=active))


async def billed_join_count(db: AsyncSession, chat_id: int) -> int | None:
    value: int | None = await db.scalar(select(func.count(GateSlotJoin.id)).where(GateSlotJoin.chat_id == chat_id))
    return value


async def delete_slot(db: AsyncSession, slot_id: int) -> None:
    """Delete a slot row by id. No commit."""
    await db.execute(delete(GateSlot).where(GateSlot.id == slot_id))
