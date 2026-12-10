"""Gate inventory: rotation, exposure cap, and billing (ADR-023 #5/#10).

The PO turned the channel gate into revenue inventory: partners buy a place in front of every viewer who
wants to watch. Two properties make that sellable rather than merely present.

**The cap is load-bearing.** Inventory is unlimited; exposure is three. Past that the gate stops being a step
and becomes a wall, and then conversion collapses for EVERY partner simultaneously — the cap protects the
product being sold, not just the viewer.

**The assignment must be reproducible.** The gate shows three channels and the membership check later asks
about three channels; if those two lists ever differ, a viewer who did everything right is refused. Deriving
the set from the viewer's own id makes disagreement impossible without storing anything.

`joins_count` is the invoice. ADR-023 settles partners on ACTUAL joins because premium viewers skip the gate:
on a flat fee they would quietly lose reach as premium grows, on CPA a skip simply does not bill.
"""

from collections.abc import Sequence
from typing import cast
import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.modules.access_entitlement.domain.gate_slots import MAX_VISIBLE, assign
from app.modules.access_entitlement.infrastructure import gate_slots
from app.infrastructure.database import Base
from app.infrastructure.models import GateSlot
from app.shared.time_utils import utcnow


@pytest.fixture
def Session():
    async def _make():
        engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    engine, maker = asyncio.run(_make())
    yield maker
    asyncio.run(engine.dispose())


def _seed(Session, n=5, **overrides):
    async def _go():
        async with Session() as s:
            for i in range(n):
                s.add(
                    GateSlot(
                        chat_id=-100_000 - i,
                        title=f"Partner {i}",
                        invite_url=f"https://t.me/+p{i}",
                        **overrides,
                    )
                )
            await s.commit()

    asyncio.run(_go())


def _for(Session, telegram_id):
    async def _go():
        async with Session() as s:
            return await gate_slots.slots_for_viewer(s, telegram_id)

    return asyncio.run(_go())


# ─────────────────────────────── the exposure cap ───────────────────────────────


def test_never_shows_more_than_three(Session):
    """THE guard. Twenty sold slots must not become a twenty-button wall."""
    _seed(Session, n=20)
    assert len(_for(Session, 12345)) == MAX_VISIBLE == 3


def test_small_inventory_is_shown_whole(Session):
    _seed(Session, n=2)
    assert len(_for(Session, 12345)) == 2


def test_empty_inventory_yields_nothing(Session):
    """No slots sold → the caller falls back to the own channel; it must not crash or invent one."""
    assert _for(Session, 12345) == []


# ─────────────────────────────── reproducible assignment ───────────────────────────────


def test_same_viewer_always_gets_the_same_slots(Session):
    """The gate renders the list and the membership check re-derives it, in different requests.

    If these ever disagree, a viewer who joined exactly what they were shown is still refused.
    """
    _seed(Session, n=10)
    first = [s.chat_id for s in _for(Session, 777)]
    for _ in range(5):
        assert [s.chat_id for s in _for(Session, 777)] == first


def test_different_viewers_spread_across_inventory(Session):
    """Fairness is the product partners are buying — every slot must actually get shown."""
    _seed(Session, n=6)

    async def _go():
        async with Session() as s:
            slots = await gate_slots.active_slots(s)
            seen: set[int] = set()
            for viewer in range(200):
                seen.update(x.chat_id for x in assign(slots, viewer))
            return seen, {x.chat_id for x in slots}

    seen, all_ids = asyncio.run(_go())
    assert seen == all_ids, "some paid slots are never shown to anyone"


def test_assign_is_pure_and_needs_no_database():
    """Deliberately a pure function: anything stored between render and verify could drift."""
    slots = [f"s{i}" for i in range(5)]
    assert assign(cast(Sequence[GateSlot], slots), 3, limit=2) == assign(cast(Sequence[GateSlot], slots), 3, limit=2)
    assert len(assign(cast(Sequence[GateSlot], slots), 3, limit=2)) == 2


# ─────────────────────────────── eligibility ───────────────────────────────


def test_inactive_slots_are_not_shown(Session):
    _seed(Session, n=3, is_active=False)
    assert _for(Session, 1) == []


def test_expired_slots_drop_out_but_keep_their_history(Session):
    """A finished campaign leaves rotation without deleting its billing record."""
    _seed(Session, n=1, expires_at=utcnow() - timedelta(hours=1))
    assert _for(Session, 1) == []

    async def _count():
        async with Session() as s:
            return len((await s.execute(select(GateSlot))).scalars().all())

    assert asyncio.run(_count()) == 1, "an expired slot was deleted — its join history is the invoice"


def test_future_expiry_still_shows(Session):
    _seed(Session, n=1, expires_at=utcnow() + timedelta(days=7))
    assert len(_for(Session, 1)) == 1


def test_priority_orders_the_base_sequence(Session):
    async def _go():
        async with Session() as s:
            s.add(GateSlot(chat_id=-1, title="low", invite_url="u", priority=0))
            s.add(GateSlot(chat_id=-2, title="high", invite_url="u", priority=10))
            await s.commit()
            return [x.title for x in await gate_slots.active_slots(s)]

    assert asyncio.run(_go())[0] == "high"


# ─────────────────────────────── billing ───────────────────────────────


def test_join_credits_the_right_slot(Session):
    _seed(Session, n=3)

    async def _go():
        async with Session() as s:
            credited = await gate_slots.record_join(s, -100_001, 555)
        async with Session() as s:
            rows = (await s.execute(select(GateSlot))).scalars().all()
        return credited, {r.chat_id: r.joins_count for r in rows}

    credited, counts = asyncio.run(_go())
    assert credited is True
    assert counts[-100_001] == 1
    assert counts[-100_000] == 0, "a join was credited to the wrong partner"


def test_the_same_viewer_is_billed_once_per_slot(Session):
    """THE invoice rule. Telegram re-sends chat_member on every leave/rejoin.

    Counting events would let one person invoice a partner arbitrarily many times — CPA means unique people,
    and the unique (chat_id, telegram_id) row is what enforces it.
    """
    _seed(Session, n=1)

    async def _go():
        results = []
        for _ in range(20):  # leave / rejoin, over and over
            async with Session() as s:
                results.append(await gate_slots.record_join(s, -100_000, 555))
        async with Session() as s:
            return results, (await s.execute(select(GateSlot))).scalar_one().joins_count

    results, count = asyncio.run(_go())
    assert count == 1, f"one viewer produced an invoice for {count} joins"
    assert results[0] is True and not any(results[1:]), "a repeat join was reported as newly billable"


def test_different_viewers_each_count(Session):
    _seed(Session, n=1)

    async def _go():
        for viewer in (1, 2, 3):
            async with Session() as s:
                await gate_slots.record_join(s, -100_000, viewer)
        async with Session() as s:
            return (await s.execute(select(GateSlot))).scalar_one().joins_count

    assert asyncio.run(_go()) == 3


def test_join_to_an_unsold_chat_credits_nobody(Session):
    """The bot administers other chats; those joins are not billable and must not raise."""
    _seed(Session, n=2)

    async def _go():
        async with Session() as s:
            return await gate_slots.record_join(s, -999_999, 555)

    assert asyncio.run(_go()) is False


def test_joined_chat_ids_reports_progress(Session):
    """Used to tell "joined one of three" from "joined all three" without spending a get_chat_member."""
    _seed(Session, n=3)

    async def _go():
        async with Session() as s:
            await gate_slots.record_join(s, -100_000, 555)
            await gate_slots.record_join(s, -100_002, 555)
        async with Session() as s:
            return await gate_slots.joined_chat_ids(s, 555)

    assert asyncio.run(_go()) == {-100_000, -100_002}


def test_progress_is_per_viewer(Session):
    _seed(Session, n=2)

    async def _go():
        async with Session() as s:
            await gate_slots.record_join(s, -100_000, 111)
        async with Session() as s:
            return await gate_slots.joined_chat_ids(s, 222)

    assert asyncio.run(_go()) == set(), "one viewer's progress leaked into another's"


def test_expired_slot_still_credits(Session):
    """Billing follows the join, not the display window — a join arriving just after expiry is still earned."""
    _seed(Session, n=1, expires_at=utcnow() - timedelta(minutes=1))

    async def _go():
        async with Session() as s:
            return await gate_slots.record_join(s, -100_000, 555)

    assert asyncio.run(_go()) is True


# ─────────────────────────────── the gate itself ───────────────────────────────


def test_gate_requires_every_assigned_channel():
    """All three sold slots are mandatory — that is what makes the placement worth buying."""
    from app.modules.access_entitlement.domain.entitlement import AccessPolicy, EntitlementContext, ViewerIdentity
    from app.modules.access_entitlement.application.entitlement import ChannelMembershipGate

    joined = {-1, -2}  # member of two of three

    async def _check(channel_id, telegram_id):
        return channel_id in joined

    gate = ChannelMembershipGate(is_member=_check)
    ctx = EntitlementContext(
        content_id="x",
        access_policy=AccessPolicy.CHANNEL_GATED,
        viewer=ViewerIdentity(telegram_id=1),
        required_channels=(-1, -2, -3),
    )
    assert asyncio.run(gate.evaluate(ctx)).allow is False

    joined.add(-3)
    assert asyncio.run(gate.evaluate(ctx)).allow is True


def test_gate_short_circuits_on_the_first_miss():
    """A deny is the funnel's most common outcome; it must cost ONE get_chat_member, not N.

    Without this the sold inventory would multiply MTProto load on the busiest path and push the shared
    membership breaker toward opening — a self-inflicted outage on the money path.
    """
    from app.modules.access_entitlement.domain.entitlement import AccessPolicy, EntitlementContext, ViewerIdentity
    from app.modules.access_entitlement.application.entitlement import ChannelMembershipGate

    calls: list[int] = []

    async def _check(channel_id, telegram_id):
        calls.append(channel_id)
        return False  # not a member of the first one

    gate = ChannelMembershipGate(is_member=_check)
    ctx = EntitlementContext(
        content_id="x",
        access_policy=AccessPolicy.CHANNEL_GATED,
        viewer=ViewerIdentity(telegram_id=1),
        required_channels=(-1, -2, -3),
    )
    asyncio.run(gate.evaluate(ctx))
    assert calls == [-1], f"a single deny cost {len(calls)} membership calls"


def test_gate_falls_back_to_the_configured_channel_when_nothing_is_sold():
    """Zero inventory must behave exactly as before ADR-023 — the change is additive."""
    from app.modules.access_entitlement.domain.entitlement import AccessPolicy, EntitlementContext, ViewerIdentity
    from app.modules.access_entitlement.application.entitlement import ChannelMembershipGate

    seen: list[int] = []

    async def _check(channel_id, telegram_id):
        seen.append(channel_id)
        return True

    gate = ChannelMembershipGate(channel_id=-555, is_member=_check)
    ctx = EntitlementContext(
        content_id="x",
        access_policy=AccessPolicy.CHANNEL_GATED,
        viewer=ViewerIdentity(telegram_id=1),
    )
    assert asyncio.run(gate.evaluate(ctx)).allow is True
    assert seen == [-555]


def test_gate_stays_fail_closed_when_a_check_raises():
    """A transport error on ANY assigned channel denies — never allow on uncertainty."""
    from app.modules.access_entitlement.domain.entitlement import AccessPolicy, EntitlementContext, ViewerIdentity
    from app.modules.access_entitlement.application.entitlement import ChannelMembershipGate

    async def _check(channel_id, telegram_id):
        if channel_id == -2:
            raise RuntimeError("telegram unreachable")
        return True

    gate = ChannelMembershipGate(is_member=_check)
    ctx = EntitlementContext(
        content_id="x",
        access_policy=AccessPolicy.CHANNEL_GATED,
        viewer=ViewerIdentity(telegram_id=1),
        required_channels=(-1, -2, -3),
    )
    decision = asyncio.run(gate.evaluate(ctx))
    assert decision.allow is False
    assert decision.reason == "membership_check_failed"
