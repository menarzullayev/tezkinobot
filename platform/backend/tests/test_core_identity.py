"""Sprint 1.9 #1 phase-1: core.users identity seam works on SQLite; platform models untouched (non-breaking)."""

import asyncio

from typing import cast

from core.db.models import Base as CoreBase
from sqlalchemy import Table
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.modules.identity_auth.infrastructure.core_identity import get_core_user, upsert_core_user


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
        await conn.run_sync(CoreBase.metadata.create_all)  # core schema on SQLite (DB-agnostic)
    async with Session() as core_db:
        # missing -> None
        assert await get_core_user(core_db, 999) is None

        # upsert creates
        u = await upsert_core_user(core_db, 123, first_name="Ali", username="ali")
        await core_db.commit()
        assert u.telegram_id == 123
        got = await get_core_user(core_db, 123)
        assert got is not None and got.first_name == "Ali" and got.username == "ali"

        # upsert updates existing
        await upsert_core_user(core_db, 123, first_name="Vali")
        await core_db.commit()
        core_user = await get_core_user(core_db, 123)
        assert core_user is not None
        assert core_user.first_name == "Vali"
    await engine.dispose()


def test_core_identity_seam_on_sqlite():
    asyncio.run(_flow())


def test_platform_user_still_has_id_pk_unchanged():
    """Non-breaking guard: platform's own User model is untouched by the seam."""
    from app.infrastructure.models import User as PlatformUser

    # __table__ is typed FromClause; for a mapped class it is a Table
    assert list(cast(Table, PlatformUser.__table__).primary_key.columns.keys()) == ["id"]
    assert "telegram_id" in PlatformUser.__table__.columns
