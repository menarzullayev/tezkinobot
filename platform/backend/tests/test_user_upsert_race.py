"""Quick-win #6: `get_or_create_user` is an idempotent, race-safe upsert.

Two near-simultaneous /start updates (deep-link + button), or the platform+core double-write, can both miss
the SELECT and race a duplicate `telegram_id` INSERT. A bare failed flush would raise IntegrityError and poison
the async session (next op -> PendingRollbackError), aborting the /start flow. The upsert now isolates the
INSERT in a SAVEPOINT and, on collision, re-SELECTs the winner's row — so BOTH updates succeed: one inserts,
the other reads. Exactly one row, no exception.

`asyncio.run` + module-global patching mirrors the existing test style (test_login_code_race, test_notifications).
The genuinely-concurrent case uses a file-backed SQLite so two sessions hold separate connections and actually
race (in-memory StaticPool serializes over one connection and can't reproduce the cross-connection collision).
"""

import asyncio
import os
import tempfile

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.modules.identity_auth.infrastructure import users as identity_users
from app.infrastructure.database import Base
from app.infrastructure.models import User

# --------------------------------------------------------------------------- core-mirror neutralizers


class _FakeCoreSession:
    """Stand-in for a core-store session: the mirror block is best-effort and irrelevant to this test."""

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def commit(self):
        return None


async def _fake_upsert_core_user(core_db, telegram_id, **kwargs):
    return None


class _EmptyResult:
    """Result stand-in whose scalar lookup is empty — forces the upsert's initial SELECT to miss."""

    def scalar_one_or_none(self):
        return None


class _MissFirstSession(AsyncSession):
    """AsyncSession whose FIRST `execute` returns an empty result, deterministically reproducing the race
    window: the initial SELECT misses even though the row already exists, so the upsert takes the INSERT path,
    collides at flush, and must recover via the SAVEPOINT re-SELECT (a real second `execute`)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._miss_first = True

    async def execute(self, statement, *args, **kwargs):
        if self._miss_first:
            self._miss_first = False
            return _EmptyResult()
        return await super().execute(statement, *args, **kwargs)


def _patch_core_mirror(monkeypatch):
    monkeypatch.setattr(identity_users, "core_async_session", lambda: _FakeCoreSession())
    monkeypatch.setattr(identity_users, "upsert_core_user", _fake_upsert_core_user)


# --------------------------------------------------------------------------- engines


def _memory_sessionmaker():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def _file_sessionmaker(path):
    # Default pool (NOT StaticPool) so each session checks out its own connection and two upserts truly race.
    # `timeout` is SQLite's busy-timeout: the loser waits for the winner's write lock, then hits the UNIQUE
    # violation (IntegrityError) rather than "database is locked".
    engine = create_async_engine(f"sqlite+aiosqlite:///{path}", connect_args={"timeout": 30})
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _create_all(engine):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def _count_users(Session: async_sessionmaker[AsyncSession], telegram_id: int) -> int:
    async with Session() as db:
        return int(
            (
                await db.execute(select(func.count()).select_from(User).where(User.telegram_id == telegram_id))
            ).scalar_one()
        )


# --------------------------------------------------------------------------- idempotency (sequential)


async def _idempotent_flow(monkeypatch):
    engine, Session = _memory_sessionmaker()
    await _create_all(engine)
    monkeypatch.setattr(identity_users, "async_session", Session)
    _patch_core_mirror(monkeypatch)

    u1 = await identity_users.get_or_create_user(555, username="a")
    u2 = await identity_users.get_or_create_user(555, username="b")  # second call: SELECT-hit path
    assert u1.id == u2.id
    assert await _count_users(Session, 555) == 1
    await engine.dispose()


def test_get_or_create_is_idempotent(monkeypatch):
    asyncio.run(_idempotent_flow(monkeypatch))


# --------------------------------------------------------------------------- SAVEPOINT isolates the collision


async def _savepoint_isolation_flow():
    """The mechanism the upsert relies on: a duplicate INSERT inside `begin_nested()` raises IntegrityError but
    leaves the OUTER transaction usable, so a follow-up SELECT still runs. Without the SAVEPOINT the failed flush
    would poison the session. Mirrors test_login_code_race's statement-level guard assertion."""
    engine, Session = _memory_sessionmaker()
    await _create_all(engine)
    async with Session() as db:
        db.add(User(telegram_id=999, username="winner"))  # the racing winner already committed its row
        await db.commit()

        raised = False
        try:
            async with db.begin_nested():
                db.add(User(telegram_id=999, username="loser"))
                await db.flush()
        except IntegrityError:
            raised = True
        assert raised

        # session survived the SAVEPOINT rollback -> the re-SELECT the upsert performs still works
        rows = (await db.execute(select(User).where(User.telegram_id == 999))).scalars().all()
        assert len(rows) == 1
        assert rows[0].username == "winner"
    await engine.dispose()


def test_savepoint_isolates_duplicate_insert():
    asyncio.run(_savepoint_isolation_flow())


# --------------------------------------------------------------------------- recovery branch (deterministic)


async def _recovery_flow(monkeypatch):
    """Drive the REAL upsert through its IntegrityError recovery branch: seed the winner row, force the initial
    SELECT to miss, and assert the collision is recovered (winner row returned, no exception, still one row)."""
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    await _create_all(engine)
    async with async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)() as seed:
        seed.add(User(telegram_id=888, username="winner"))  # the racing winner already committed
        await seed.commit()

    Session = async_sessionmaker(engine, class_=_MissFirstSession, expire_on_commit=False)
    monkeypatch.setattr(identity_users, "async_session", Session)
    _patch_core_mirror(monkeypatch)

    user = await identity_users.get_or_create_user(888, username="loser")
    assert user.telegram_id == 888
    assert user.username == "winner"  # recovered the winner's row, did not overwrite it
    assert await _count_users(async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False), 888) == 1
    await engine.dispose()


def test_upsert_recovers_from_insert_collision(monkeypatch):
    asyncio.run(_recovery_flow(monkeypatch))


# --------------------------------------------------------------------------- concurrent (real race)


async def _concurrent_flow(monkeypatch, path):
    engine, Session = _file_sessionmaker(path)
    await _create_all(engine)
    monkeypatch.setattr(identity_users, "async_session", Session)
    _patch_core_mirror(monkeypatch)

    # Fire several upserts for the same telegram_id at once. Whoever loses the INSERT race recovers via the
    # SAVEPOINT re-SELECT — every call must return the same row and none may raise.
    users = await asyncio.gather(*(identity_users.get_or_create_user(777, username=f"c{i}") for i in range(6)))
    ids = {u.id for u in users}
    assert len(ids) == 1  # all callers observed the one winning row
    assert await _count_users(Session, 777) == 1  # exactly one row inserted
    await engine.dispose()


def test_concurrent_get_or_create_single_row_no_exception(monkeypatch):
    fd, path = tempfile.mkstemp(suffix=".sqlite")
    os.close(fd)
    try:
        asyncio.run(_concurrent_flow(monkeypatch, path))
    finally:
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(path + suffix)
            except FileNotFoundError:
                pass
