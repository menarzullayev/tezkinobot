"""DB-agnostic: core sxemasi SQLite'da ham create_all bo'ladi (FTS funksional indeks faqat Postgres'da).

Owner qarori: DB Postgres/MySQL/SQLite'da moslashuvchan ishlasin. Bu test core sxemasi Postgres-only
xususiyatsiz (FTS GIN) boshqa dialektda ham qurilishini kafolatlaydi.
"""

import asyncio

from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import create_async_engine

from core.db.models import Base

IN_TABLES = {
    "mediacontent",
    "movies",
    "series",
    "cartoons",
    "media_files",
    "episodes",
    "users",
    "favorites",
    "resume",
}


async def _create_all_sqlite():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        tables = set(await conn.run_sync(lambda c: inspect(c).get_table_names()))
        indexes = await conn.run_sync(lambda c: inspect(c).get_indexes("mediacontent"))
    await engine.dispose()
    return tables, {i["name"] for i in indexes}


def test_core_schema_creates_on_sqlite():
    tables, idx = asyncio.run(_create_all_sqlite())
    assert IN_TABLES <= tables, f"missing tables on SQLite: {IN_TABLES - tables}"
    # FTS funksional GIN indeks Postgres-only (ddl_if) -> SQLite'da yo'q
    assert "ix_mediacontent_fts" not in idx
