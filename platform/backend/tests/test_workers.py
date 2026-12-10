"""Background workers: expired login-code cleanup (SEC7) + periodic worker start/stop lifecycle."""

import asyncio
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.infrastructure.database import Base
from app.infrastructure.models import LoginCode
from app.shared.time_utils import utcnow
from app.infrastructure.workers import (
    BACKOFF_EXP_CAP,
    MAX_BACKOFF_SECONDS,
    BackgroundWorkers,
    _backoff_delay,
    cleanup_expired_login_codes,
)


async def _cleanup_flow():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as db:
        db.add(LoginCode(code="OLD001", expires_at=utcnow() - timedelta(minutes=10)))
        db.add(LoginCode(code="OLD002", expires_at=utcnow() - timedelta(seconds=1)))
        db.add(LoginCode(code="LIVE01", expires_at=utcnow() + timedelta(minutes=10)))
        await db.commit()

    deleted = await cleanup_expired_login_codes(session_factory=Session)
    assert deleted == 2

    async with Session() as db:
        remaining = (await db.execute(select(func.count(LoginCode.id)))).scalar_one()
        codes = (await db.execute(select(LoginCode.code))).scalars().all()
    assert remaining == 1 and codes == ["LIVE01"]
    await engine.dispose()


def test_cleanup_expired_login_codes():
    asyncio.run(_cleanup_flow())


async def _lifecycle_flow():
    ticks = {"n": 0}

    async def job():
        ticks["n"] += 1

    workers = BackgroundWorkers()
    workers.start([("fast", job, 0.01)])
    await asyncio.sleep(0.06)
    await workers.stop()
    ran = ticks["n"]
    assert ran >= 1  # job executed at least once
    assert workers._tasks == []  # tasks cleaned up
    # after stop, no further ticks
    await asyncio.sleep(0.03)
    assert ticks["n"] == ran


def test_background_workers_start_stop():
    asyncio.run(_lifecycle_flow())


# --------------------------------------------------------------------------- quick-win #7: self-healing backoff


def test_backoff_delay_success_is_normal_interval():
    # happy path: no failures → the plain interval (behavior-preserving)
    assert _backoff_delay(30.0, 0) == 30.0
    assert _backoff_delay(30.0, -1) == 30.0  # defensive: never below the interval


def test_backoff_delay_escalates_and_caps():
    # each consecutive failure doubles the wait ...
    assert _backoff_delay(10.0, 1) == 20.0
    assert _backoff_delay(10.0, 2) == 40.0
    assert _backoff_delay(10.0, 3) == 80.0
    # ... monotonically ...
    seq = [_backoff_delay(10.0, n) for n in range(1, 8)]
    assert seq == sorted(seq)
    # ... but is capped both by the exponent and by MAX_BACKOFF_SECONDS
    assert _backoff_delay(10.0, 100) == MAX_BACKOFF_SECONDS
    assert _backoff_delay(1.0, BACKOFF_EXP_CAP + 5) == min(1.0 * 2**BACKOFF_EXP_CAP, MAX_BACKOFF_SECONDS)


async def _self_heal_flow():
    """A job that fails its first two runs then recovers must NOT kill the loop — it keeps being invoked (the
    loop self-heals on the next success) rather than dying after the first traceback."""
    calls = {"n": 0}

    async def flaky():
        calls["n"] += 1
        if calls["n"] <= 2:
            raise RuntimeError("boom")

    workers = BackgroundWorkers()
    workers.start([("flaky", flaky, 0.01)])
    await asyncio.sleep(0.25)
    await workers.stop()
    # survived 2 failures AND kept running after recovery (would be exactly 1 if the first exception killed it)
    assert calls["n"] >= 3


def test_run_periodic_self_heals_after_failures():
    asyncio.run(_self_heal_flow())
