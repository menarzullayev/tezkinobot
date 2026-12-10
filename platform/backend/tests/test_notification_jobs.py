"""EP-4 reliability quick-win #4 — durable notification/broadcast trigger queue.

Exercises the enqueue → worker-drain → status-transition path (the same `enqueue_job` the admin endpoints call),
plus crash recovery (a row left 'running' by a crash is reclaimed + retried) and the bounded retry/failure of a
job that keeps erroring. Delivery (`send_to`) is patched to a capturing fake, so no live bot is needed.
"""

import asyncio
from typing import Any
import json

from core.db.models import Base as CoreBase
from core.db.models.library import ResumePosition
from core.db.models.media import Movie
from core.db.models.profile import ViewerProfile
from core.db.models.user import User as CoreUser
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.modules.notifications.infrastructure.service as notif
from app.infrastructure.database import Base as PlatformBase
from app.infrastructure.models import NotificationJob, User
from app.modules.notifications.infrastructure.jobs import MAX_ATTEMPTS, drain_notification_jobs, enqueue_job
from app.shared.time_utils import utcnow

_SENT: list[Any] = []


async def _fake_send(telegram_id: int, text: str) -> bool:
    _SENT.append((telegram_id, text))
    return True


async def _db(base):
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(base.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


# --------------------------------------------------------------------------- enqueue → drain → done


async def _broadcast_flow():
    _SENT.clear()
    peng, PS = await _db(PlatformBase)
    ceng, CS = await _db(CoreBase)  # unused for broadcast, but the drain signature needs a core factory
    async with PS() as db:
        db.add_all([User(telegram_id=1), User(telegram_id=2)])
        await db.commit()
        job_id = await enqueue_job(db, "broadcast", {"text": "Salom!", "category": "promos"})

    # freshly enqueued row is pending, unattempted
    async with PS() as db:
        job = await db.get(NotificationJob, job_id)
        assert job.status == "pending" and job.attempts == 0

    res = await drain_notification_jobs(session_factory=PS, core_session_factory=CS)
    assert res == {"processed": 1, "failed": 0}

    async with PS() as db:
        job = await db.get(NotificationJob, job_id)
        assert job.status == "done" and job.attempts == 1
        assert json.loads(job.result)["sent"] == 2
        assert job.started_at is not None and job.finished_at is not None
    assert {t for t, _ in _SENT} == {1, 2}

    # draining an empty queue is a no-op and does not re-run the done job (dedup + not-pending)
    _SENT.clear()
    res2 = await drain_notification_jobs(session_factory=PS, core_session_factory=CS)
    assert res2 == {"processed": 0, "failed": 0}
    assert _SENT == []
    await peng.dispose()
    await ceng.dispose()


def test_enqueue_broadcast_drains_to_done(monkeypatch):
    monkeypatch.setattr(notif, "send_to", _fake_send)
    asyncio.run(_broadcast_flow())


# --------------------------------------------------------------------------- reminders (cross-store) → drain


async def _reminders_flow():
    _SENT.clear()
    peng, PS = await _db(PlatformBase)
    ceng, CS = await _db(CoreBase)
    async with PS() as pdb, CS() as cdb:
        pdb.add(User(telegram_id=1))
        await pdb.commit()
        cdb.add(CoreUser(telegram_id=1))
        film = Movie(numeric_id=500, title="Stale Film", is_published=True)
        cdb.add(film)
        await cdb.flush()
        # resume/favorites are scoped by profile_id (FK to viewer_profiles): one default profile per user
        cdb.add_all(ViewerProfile(id=t, owner_telegram_id=t, name=f"P{t}", name_key=f"p{t}") for t in (1,))
        await cdb.flush()
        cdb.add(
            ResumePosition(
                user_telegram_id=1, profile_id=1, mediacontent_id=film.id, position_seconds=300, duration_seconds=6000
            )
        )
        await cdb.commit()
        # backdate the resume so it's stale (bypass onupdate=now via a fresh fetch + explicit set)
        from datetime import timedelta

        from sqlalchemy import update as sa_update

        await cdb.execute(sa_update(ResumePosition).values(updated_at=utcnow() - timedelta(days=10)))
        await cdb.commit()

    async with PS() as db:
        job_id = await enqueue_job(db, "reminders", {"stale_days": 3})

    res = await drain_notification_jobs(session_factory=PS, core_session_factory=CS)
    assert res == {"processed": 1, "failed": 0}
    async with PS() as db:
        job = await db.get(NotificationJob, job_id)
        assert job.status == "done"
        assert json.loads(job.result)["sent"] == 1
    assert _SENT and _SENT[0][0] == 1
    await peng.dispose()
    await ceng.dispose()


def test_enqueue_reminders_drains_cross_store(monkeypatch):
    monkeypatch.setattr(notif, "send_to", _fake_send)
    asyncio.run(_reminders_flow())


# --------------------------------------------------------------------------- crash recovery


async def _crash_recovery_flow():
    """A job left 'running' by a crash mid-run is reclaimed on the next drain and retried to completion."""
    _SENT.clear()
    peng, PS = await _db(PlatformBase)
    ceng, CS = await _db(CoreBase)
    async with PS() as db:
        db.add(User(telegram_id=7))
        # simulate the crash: a claimed-but-never-finished row (status running, one attempt already spent)
        db.add(
            NotificationJob(
                kind="broadcast",
                params=json.dumps({"text": "Recover me", "category": "promos"}),
                status="running",
                attempts=1,
                started_at=utcnow(),
            )
        )
        await db.commit()

    res = await drain_notification_jobs(session_factory=PS, core_session_factory=CS)
    assert res == {"processed": 1, "failed": 0}
    async with PS() as db:
        job = (await db.execute(select(NotificationJob))).scalars().one()
        assert job.status == "done"
        assert job.attempts == 2  # reclaimed (running→pending) then re-claimed for the retry
    assert _SENT and _SENT[0][0] == 7
    await peng.dispose()
    await ceng.dispose()


def test_crash_running_row_is_reclaimed_and_completed(monkeypatch):
    monkeypatch.setattr(notif, "send_to", _fake_send)
    asyncio.run(_crash_recovery_flow())


async def _poison_reclaim_flow():
    """A 'running' row that has already burned MAX_ATTEMPTS is reclaimed as failed, not retried forever."""
    peng, PS = await _db(PlatformBase)
    ceng, CS = await _db(CoreBase)
    async with PS() as db:
        db.add(
            NotificationJob(
                kind="broadcast",
                params=json.dumps({"text": "x"}),
                status="running",
                attempts=MAX_ATTEMPTS,
            )
        )
        await db.commit()

    res = await drain_notification_jobs(session_factory=PS, core_session_factory=CS)
    assert res == {"processed": 0, "failed": 0}  # reclaimed→failed directly, never re-executed
    async with PS() as db:
        job = (await db.execute(select(NotificationJob))).scalars().one()
        assert job.status == "failed" and job.finished_at is not None
    await peng.dispose()
    await ceng.dispose()


def test_crash_running_row_past_max_attempts_fails():
    asyncio.run(_poison_reclaim_flow())


# --------------------------------------------------------------------------- bounded error retry


async def _error_retry_flow():
    """A job whose execution keeps erroring (here: an invalid broadcast category → ValueError before any send)
    stays 'pending' and retries on later drains, then flips to 'failed' once it hits MAX_ATTEMPTS."""
    peng, PS = await _db(PlatformBase)
    ceng, CS = await _db(CoreBase)
    async with PS() as db:
        # bad category never passes the endpoint validation, but drive the worker's error path directly
        job_id = await enqueue_job(db, "broadcast", {"text": "x", "category": "not_a_category"})

    for expected_attempts in range(1, MAX_ATTEMPTS):  # drains 1..MAX_ATTEMPTS-1 → still retrying (pending)
        res = await drain_notification_jobs(session_factory=PS, core_session_factory=CS)
        assert res == {"processed": 0, "failed": 0}
        async with PS() as db:
            job = await db.get(NotificationJob, job_id)
            assert job.status == "pending" and job.attempts == expected_attempts
            assert job.error is not None

    # the drain that reaches MAX_ATTEMPTS marks it permanently failed
    res = await drain_notification_jobs(session_factory=PS, core_session_factory=CS)
    assert res == {"processed": 0, "failed": 1}
    async with PS() as db:
        job = await db.get(NotificationJob, job_id)
        assert job.status == "failed" and job.attempts == MAX_ATTEMPTS
    await peng.dispose()
    await ceng.dispose()


def test_erroring_job_retries_then_fails_at_max_attempts():
    asyncio.run(_error_retry_flow())
