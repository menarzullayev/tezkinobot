"""ADR-021 measurement — the two rules that make it safe to leave in the request path.

1. A measurement failure must never become a product failure (`record` never raises).
2. A failed write must not poison the caller's session — otherwise a *measurement* bug takes down the *gate*.
   This repo already learned that in `notifications._mark_sent`; the SAVEPOINT is the fix and this pins it.

Plus the retention sweep, which ADR-021 makes mandatory: the event log is the only table that grows with
TRAFFIC rather than content, on a SQLite store.
"""

import asyncio
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.infrastructure import analytics
from app.infrastructure.database import Base as PlatformBase
from app.infrastructure.models import AnalyticsEvent, User
from app.shared.time_utils import utcnow


async def _db():
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(PlatformBase.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _count(db: AsyncSession) -> int:
    return len((await db.execute(select(AnalyticsEvent))).scalars().all())


# ─────────────────────────────── recording ───────────────────────────────


async def _record_flow():
    engine, Session = await _db()
    async with Session() as db:
        ok = await analytics.record(
            db, analytics.EVT_TICKET_ISSUED, user_ref=7, content_ref="as-1", policy="channel_gated"
        )
        assert ok is True
        row = (await db.execute(select(AnalyticsEvent))).scalars().one()
        assert row.name == "ticket.issued"
        assert row.user_ref == 7
        assert row.content_ref == "as-1"
        assert '"policy":"channel_gated"' in row.props

        # Anonymous traffic (browser, no verified initData) records with a NULL user_ref — that NULL is the
        # signal that separates browser from Mini App now that everything is CHANNEL_GATED.
        await analytics.record(db, analytics.EVT_GATE_DENIED, content_ref="as-2", required_action="login")
        anon = (
            (await db.execute(select(AnalyticsEvent).where(AnalyticsEvent.name == analytics.EVT_GATE_DENIED)))
            .scalars()
            .one()
        )
        assert anon.user_ref is None
    await engine.dispose()


def test_record_writes_event_with_props():
    asyncio.run(_record_flow())


def test_record_with_no_session_is_a_noop():
    """Handlers are unit-tested without an injected session; measurement must not force one to exist."""
    assert asyncio.run(analytics.record(None, analytics.EVT_PLAY_STARTED)) is False


async def _kill_switch_flow():
    engine, Session = await _db()
    async with Session() as db:
        analytics.settings.analytics_enabled = False
        try:
            assert await analytics.record(db, analytics.EVT_TICKET_ISSUED) is False
            assert await _count(db) == 0
        finally:
            analytics.settings.analytics_enabled = True
    await engine.dispose()


def test_kill_switch_disables_recording():
    asyncio.run(_kill_switch_flow())


async def _survives_bad_payload_flow():
    engine, Session = await _db()
    async with Session() as db:

        class Unserialisable:
            def __repr__(self):
                raise RuntimeError("boom")

        # `default=str` is attempted first; a repr that explodes must still not reach the caller.
        ok = await analytics.record(db, analytics.EVT_PLAY_STARTED, weird=Unserialisable())
        assert ok in (True, False)  # either encoded-as-empty or skipped — never an exception

        # An over-long payload is truncated rather than stored whole.
        await analytics.record(db, analytics.EVT_PLAY_STARTED, blob="x" * 5000)
        rows = (await db.execute(select(AnalyticsEvent))).scalars().all()
        assert all(len(r.props) <= 2100 for r in rows)
    await engine.dispose()


def test_record_never_raises_on_bad_props():
    asyncio.run(_survives_bad_payload_flow())


async def _session_not_poisoned_flow():
    """THE load-bearing test: a failed analytics write must leave the caller's session usable.

    Forced by writing a `name` far longer than the column: SQLite tolerates it, so instead we drop the table
    to guarantee the INSERT fails, then assert the session still serves a normal query afterwards.
    """
    engine, Session = await _db()
    async with Session() as db:
        await db.execute(update(User).values())  # ensure a transaction is open
        from sqlalchemy import text

        await db.execute(text("DROP TABLE analytics_events"))
        await db.commit()

        ok = await analytics.record(db, analytics.EVT_GATE_DENIED, content_ref="as-1")
        assert ok is False  # it failed…

        # …and the session is still alive: this would raise PendingRollbackError without the SAVEPOINT.
        alive = (await db.execute(select(User))).scalars().all()
        assert alive == []
    await engine.dispose()


def test_failed_write_does_not_poison_the_session():
    asyncio.run(_session_not_poisoned_flow())


# ─────────────────────────────── retention + rollup ───────────────────────────────


async def _retention_flow():
    engine, Session = await _db()
    async with Session() as db:
        await analytics.record(db, analytics.EVT_TICKET_ISSUED, content_ref="new")
        await analytics.record(db, analytics.EVT_TICKET_ISSUED, content_ref="old")
        # Age one row past the window (explicit UPDATE bypasses the column default).
        await db.execute(
            update(AnalyticsEvent)
            .where(AnalyticsEvent.content_ref == "old")
            .values(created_at=utcnow() - timedelta(days=120))
        )
        await db.commit()

        removed = await analytics.purge_expired(db, retention_days=90)
        await db.commit()
        assert removed == 1
        remaining = (await db.execute(select(AnalyticsEvent))).scalars().all()
        assert [r.content_ref for r in remaining] == ["new"]

        # retention_days=0 disables the sweep entirely (kept for tests / opt-out).
        assert await analytics.purge_expired(db, retention_days=0) == 0
    await engine.dispose()


def test_retention_purges_only_expired():
    asyncio.run(_retention_flow())


async def _funnel_flow():
    engine, Session = await _db()
    async with Session() as db:
        for _ in range(3):
            await analytics.record(db, analytics.EVT_GATE_DENIED, content_ref="as-1")
        await analytics.record(db, analytics.EVT_TICKET_ISSUED, content_ref="as-1")
        counts = await analytics.funnel_counts(db, hours=24)
        assert counts == {"gate.denied": 3, "ticket.issued": 1}
    await engine.dispose()


def test_funnel_counts_group_by_event():
    asyncio.run(_funnel_flow())
