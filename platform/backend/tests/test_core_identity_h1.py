"""H1: core identity SoT — mirror, overlay, backfill."""

import asyncio

from core.db.models.base import Base as CoreBase
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.modules.identity_auth.infrastructure.core_identity import (
    backfill_platform_users_to_core,
    get_core_user,
    overlay_platform_user_from_core,
    upsert_core_user,
)
from app.infrastructure.database import Base as PlatformBase
from app.infrastructure.models import User as PlatformUser


def _engines():
    p_engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    c_engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    return (
        p_engine,
        async_sessionmaker(p_engine, class_=AsyncSession, expire_on_commit=False),
        c_engine,
        async_sessionmaker(c_engine, class_=AsyncSession, expire_on_commit=False),
    )


async def _flow(monkeypatch):
    p_engine, PSession, c_engine, CSession = _engines()
    async with p_engine.begin() as conn:
        await conn.run_sync(PlatformBase.metadata.create_all)
    async with c_engine.begin() as conn:
        await conn.run_sync(CoreBase.metadata.create_all)

    # Point core_store + database sessions at these in-memory engines.
    import app.modules.identity_auth.infrastructure.core_identity as ident
    from app.infrastructure import core_store, database

    monkeypatch.setattr(core_store, "core_async_session", CSession)
    monkeypatch.setattr(database, "async_session", PSession)
    monkeypatch.setattr(ident, "core_async_session", CSession, raising=False)

    async with PSession() as db:
        db.add(PlatformUser(telegram_id=1001, username="plat", first_name="P", last_name="L"))
        await db.commit()

    # Backfill platform → core
    n = await backfill_platform_users_to_core()
    assert n == 1

    async with CSession() as cdb:
        core = await get_core_user(cdb, 1001)
        assert core is not None
        assert core.username == "plat"
        # Core becomes SoT with a newer profile
        await upsert_core_user(cdb, 1001, username="core_user", first_name="Core", last_name="Name")
        await cdb.commit()

    async with PSession() as db:
        user = (await db.execute(select(PlatformUser).where(PlatformUser.telegram_id == 1001))).scalar_one()
        await overlay_platform_user_from_core(user)
        assert user.username == "core_user"
        assert user.first_name == "Core"
        assert user.last_name == "Name"
        assert user.id is not None  # surrogate PK preserved

    await p_engine.dispose()
    await c_engine.dispose()


def test_h1_backfill_and_overlay(monkeypatch):
    asyncio.run(_flow(monkeypatch))
