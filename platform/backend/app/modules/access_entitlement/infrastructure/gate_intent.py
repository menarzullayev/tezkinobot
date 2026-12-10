"""Remember which film a viewer was blocked on, so joining the channel resumes it (ADR-023 #6/#7).

The gate is the funnel's most expensive moment. A viewer inside the Mini App taps play, is told to join a
channel, and LEAVES for Telegram — at which point the Mini App context is gone. Every Uzbek competitor bot
observed on 2026-07-20 makes them start over from the code at this point.

This module is the memory that avoids that. The API records an intent when a JOIN_CHANNEL gate denies; the
bot watches Telegram's ``chat_member`` update and, the moment the viewer actually joins, sends them the film
they wanted — unprompted, with no button pressed and nothing re-typed.

Server-side rather than in a callback payload deliberately: the return trip arrives as a membership update,
not as a button press, so there is no callback to carry state in.

Failure policy matches ``analytics``: recording is best-effort and never breaks the gate response. Consuming
is not — a failure there means the viewer silently gets nothing, so it is logged loudly.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.dml_rowcount import dml_rowcount
from app.infrastructure.models import GateIntent
from app.shared.time_utils import utcnow

logger = logging.getLogger("tezkino.gate_intent")

# An intent older than this is stale: the viewer moved on, and resuming a film they no longer want reads as
# the bot being confused rather than helpful. Generous enough to survive "join the channel, get distracted,
# come back after lunch".
INTENT_TTL = timedelta(hours=24)


async def remember(db: AsyncSession | None, telegram_id: int | None, content_ref: str | None) -> bool:
    """Record that this viewer was blocked on this film. Returns True if stored; NEVER raises.

    **This COMMITS**, for the same reason ``analytics.record`` does: the gate handler runs a read-only session
    nobody commits, so a flush-only row would vanish at session close.

    Anonymous viewers (no telegram_id) are skipped — there is nobody to deliver to later.
    """
    if db is None or not telegram_id or not content_ref:
        return False
    try:
        async with db.begin_nested():  # SAVEPOINT — never poison the caller's session
            # One row per viewer: replace rather than accumulate, so the delivery is always the LAST film they
            # actually wanted. A stale resume is worse than none.
            #
            # UPDATE-then-INSERT rather than DELETE-then-INSERT: two concurrent denies for the same viewer
            # could both delete, then both insert, and one loses the unique index — leaving whichever film
            # happened to commit first, which is the OLDER intent. Updating in place has no such window.
            updated = await db.execute(
                update(GateIntent)
                .where(GateIntent.telegram_id == telegram_id)
                .values(content_ref=content_ref, created_at=utcnow())
            )
            if not dml_rowcount(updated):
                db.add(GateIntent(telegram_id=telegram_id, content_ref=content_ref))
        await db.commit()
        return True
    except Exception:
        logger.debug("gate intent not recorded for telegram_id=%s", telegram_id, exc_info=True)
        return False


async def peek(db: AsyncSession, telegram_id: int) -> bool:
    """True when this viewer has a fresh pending intent. Read-only: nothing is claimed or removed.

    Used to decide whether a join is worth checking the rest of the gate for. Only `consume` takes the intent.
    """
    row = (await db.execute(select(GateIntent.created_at).where(GateIntent.telegram_id == telegram_id))).first()
    if row is None:
        return False
    created_at = row[0]
    return created_at is not None and utcnow() - created_at < INTENT_TTL


async def consume(db: AsyncSession, telegram_id: int) -> str | None:
    """Take and clear this viewer's pending intent. Returns the content_ref, or None.

    Deletes on read: delivery happens once. A second join event (leave/rejoin, or Telegram re-sending an
    update) must not re-send the same film — that reads as spam, and the bot being blocked is the single most
    expensive outcome in the funnel.

    Expired intents are treated as absent AND removed, so the TTL is enforced on the read path even if the
    sweep has not run.
    """
    # DELETE ... RETURNING, not SELECT-then-DELETE. Two `chat_member` updates for the same viewer can arrive
    # concurrently (Telegram retries, or the last two slots complete together); with a read-then-delete both
    # would read the same row and BOTH would send the film. The delete is the claim, and exactly one caller
    # can win it.
    result = await db.execute(
        delete(GateIntent)
        .where(GateIntent.telegram_id == telegram_id)
        .returning(GateIntent.content_ref, GateIntent.created_at)
    )
    row = result.first()
    await db.commit()
    if row is None:
        return None  # somebody else claimed it (or there was none) — deliver nothing, never twice
    content_ref, created_at = row
    fresh = created_at is not None and utcnow() - created_at < INTENT_TTL
    return content_ref if fresh else None


async def purge_expired(db: AsyncSession) -> int:
    """Drop intents past their TTL. Returns the number removed.

    Unfulfilled intents accumulate — a viewer who is blocked and never joins leaves a row behind. On SQLite on
    a single box (the standing constraint until ~10K users) unbounded growth is a real cost, so this runs with
    the other retention sweeps.
    """
    cutoff = utcnow() - INTENT_TTL
    result = await db.execute(delete(GateIntent).where(GateIntent.created_at < cutoff))
    await db.commit()
    return dml_rowcount(result)
