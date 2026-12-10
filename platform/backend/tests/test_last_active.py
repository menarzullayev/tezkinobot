"""``User.last_active`` must track activity, not creation (ADR-023 #20).

The bug: nothing on the bot path ever wrote this column. `resolve_user` INSERTed on first contact and pure
SELECTed thereafter, and `onupdate=utcnow` only fires on an actual UPDATE — so `last_active` stayed frozen at
`created_at` forever. The admin panel's "active 24h" therefore counted NEW USERS while claiming to count
active ones, and it agreed with the "new" figure exactly, which is why it looked plausible.

ADR-023 #20 puts real user figures on the first screen. A metric that silently means something else is worse
than no metric, so this is a precondition for that decision, not a nicety.

Pinned here:
  * a returning user's `last_active` moves (the actual fix);
  * `is_new` still comes from the INSERT and is NOT re-derived from the timestamp;
  * the write is throttled, so the File Manager calling this per operation does not write on every tap.
"""

import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.modules.identity_auth.infrastructure import users as identity_users
from app.infrastructure.database import Base
from app.infrastructure.models import User
from app.shared.time_utils import utcnow

UID = 987654


@pytest.fixture
def db(monkeypatch):
    """A private in-memory store bound into users for the duration of one test."""

    async def _make():
        engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    engine, Session = asyncio.run(_make())
    monkeypatch.setattr(identity_users, "async_session", Session)

    # The core-store mirror is a separate engine and irrelevant here; its failure path is already
    # non-breaking, but stubbing keeps the test about last_active only.
    async def _noop(*a, **k):
        return None

    monkeypatch.setattr(identity_users, "upsert_core_user", _noop)
    yield Session
    asyncio.run(engine.dispose())


def _read(Session: async_sessionmaker[AsyncSession]) -> User:
    async def _go() -> User:
        async with Session() as s:
            user: User = (await s.execute(select(User).where(User.telegram_id == UID))).scalar_one()
            return user

    return asyncio.run(_go())


def _set_last_active(Session, when):
    async def _go():
        async with Session() as s:
            row = (await s.execute(select(User).where(User.telegram_id == UID))).scalar_one()
            row.last_active = when
            await s.commit()

    asyncio.run(_go())


# ─────────────────────────────── the fix ───────────────────────────────


def test_returning_user_activity_is_recorded(db):
    """THE regression guard: a second contact must move the column."""
    asyncio.run(identity_users.resolve_user(UID, "u", "U", None))

    stale = utcnow() - timedelta(hours=6)
    _set_last_active(db, stale)

    asyncio.run(identity_users.resolve_user(UID, "u", "U", None))

    assert _read(db).last_active > stale, "a returning user did not register as active — the metric is a lie again"


def test_active_within_24h_counts_returning_users_not_just_new_ones(db):
    """The panel's actual query, against a user created outside the window."""
    asyncio.run(identity_users.resolve_user(UID, "u", "U", None))

    async def _age_the_row():
        async with db() as s:
            row = (await s.execute(select(User).where(User.telegram_id == UID))).scalar_one()
            row.created_at = utcnow() - timedelta(days=30)
            row.last_active = utcnow() - timedelta(days=30)
            await s.commit()

    asyncio.run(_age_the_row())
    asyncio.run(identity_users.resolve_user(UID, "u", "U", None))  # they come back today

    since = utcnow() - timedelta(hours=24)
    row = _read(db)
    assert row.created_at < since, "precondition: this user is not new"
    assert row.last_active >= since, "a month-old user active today was not counted as active"


# ─────────────────────────────── what must NOT change ───────────────────────────────


def test_is_new_still_comes_from_the_insert(db):
    """`last_active` moving must not make a returning user look new (or vice versa)."""
    _, first = asyncio.run(identity_users.resolve_user(UID, "u", "U", None))
    _, second = asyncio.run(identity_users.resolve_user(UID, "u", "U", None))
    assert first is True
    assert second is False, "a returning user was reported as first contact"

    # …and still false long after the row was created, when the timestamps have diverged.
    _set_last_active(db, utcnow() - timedelta(days=90))
    _, third = asyncio.run(identity_users.resolve_user(UID, "u", "U", None))
    assert third is False


def test_write_is_throttled(db):
    """Rapid calls must not each issue an UPDATE — the File Manager calls resolve_user per operation."""
    asyncio.run(identity_users.resolve_user(UID, "u", "U", None))
    first = _read(db).last_active

    for _ in range(5):
        asyncio.run(identity_users.resolve_user(UID, "u", "U", None))

    assert _read(db).last_active == first, (
        "last_active was rewritten within the throttle window — every bot tap now costs a write"
    )


def test_throttle_window_is_far_finer_than_the_metric_window(db):
    """The throttle may be coarse, but never coarse enough to blur a 24h 'active' bucket."""
    assert timedelta(hours=1) > identity_users._ACTIVITY_TOUCH_AFTER
