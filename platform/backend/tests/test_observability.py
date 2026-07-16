"""Readiness check (observability): OK when both stores reachable, fail-closed when a dependency is down."""

import asyncio

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.observability import check_readiness


def _mem_sessionmaker():
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    return engine, async_sessionmaker(engine)


def test_readiness_ok_when_both_stores_reachable():
    async def run():
        e1, sm1 = _mem_sessionmaker()
        e2, sm2 = _mem_sessionmaker()
        ok, deps = await check_readiness(db_sessionmaker=sm1, core_sessionmaker=sm2)
        assert ok is True
        assert deps == {"database": "ok", "core_store": "ok"}
        await e1.dispose()
        await e2.dispose()

    asyncio.run(run())


def test_readiness_fails_closed_when_core_store_down():
    async def run():
        e1, sm1 = _mem_sessionmaker()

        def broken():
            raise RuntimeError("core store unreachable")

        ok, deps = await check_readiness(db_sessionmaker=sm1, core_sessionmaker=broken)
        assert ok is False
        assert deps == {"database": "ok", "core_store": "error"}
        await e1.dispose()

    asyncio.run(run())
