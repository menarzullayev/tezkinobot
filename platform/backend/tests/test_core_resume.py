"""Sprint 1.9 #2 phase-1: core resume seam works on SQLite; platform WatchProgress untouched (non-breaking)."""

import asyncio

from core.db.models import Base as CoreBase
from core.db.models.media import Movie
from core.db.models.user import User as CoreUser
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.modules.identity_auth.infrastructure.core_profiles import ensure_default_profile
from app.modules.library.infrastructure.resume import get_resume, upsert_resume


def _core_sessionmaker():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _flow():
    engine, Session = _core_sessionmaker()
    async with engine.begin() as conn:
        await conn.run_sync(CoreBase.metadata.create_all)
    async with Session() as db:
        # FK prerequisites: a core user + profile + a core content
        db.add(CoreUser(telegram_id=123, is_active=True))
        movie = Movie(numeric_id=111, title="Kalaxari tuzog'i")
        db.add(movie)
        await db.flush()
        profile = await ensure_default_profile(db, 123)

        # no resume yet
        assert await get_resume(db, 123, profile.id, movie.id) is None

        # upsert creates
        r = await upsert_resume(db, 123, profile.id, movie.id, position_seconds=100)
        await db.commit()
        assert r.position_seconds == 100

        # upsert updates
        await upsert_resume(db, 123, profile.id, movie.id, position_seconds=250)
        await db.commit()
        resume = await get_resume(db, 123, profile.id, movie.id)
        assert resume is not None
        assert resume.position_seconds == 250
    await engine.dispose()


def test_core_resume_seam_on_sqlite():
    asyncio.run(_flow())


def test_platform_watchprogress_still_present_unchanged():
    """Non-breaking guard: platform's WatchProgress model is untouched (FK to users.id retained)."""
    from app.infrastructure.models import WatchProgress

    targets = {fk.target_fullname for c in WatchProgress.__table__.columns for fk in c.foreign_keys}
    assert "users.id" in targets  # platform resume still FK-s platform users.id (unchanged)
