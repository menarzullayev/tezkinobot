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

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models import GateSlot, GateSlotJoin
from .time_utils import utcnow

logger = logging.getLogger("tezkino.gate_slots")

# Hard ceiling on what one viewer is asked to join (ADR-023 #10).
MAX_VISIBLE = 3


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
