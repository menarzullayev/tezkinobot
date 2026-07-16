"""Background workers: expired login-code cleanup (SEC7) + periodic worker start/stop lifecycle."""

import asyncio
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import LoginCode  # noqa: F401 (register table)
from app.time_utils import utcnow
from app.workers import BackgroundWorkers, cleanup_expired_login_codes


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
