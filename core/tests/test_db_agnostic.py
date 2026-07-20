"""DB-agnostic: core sxemasi SQLite'da ham create_all bo'ladi.

Owner qarori: DB moslashuvchan ishlasin. HOLAT (2026-07-20 portability audit): Postgres va SQLite —
**qo'llab-quvvatlanadi va CI'da test qilinadi**; MySQL — **niyat, kod emas** (async driver yo'q, CI yo'q,
`nulls_last()` MySQL sintaksisida mavjud emas). Bu test faqat SQLite'ni tegadi. Qidiruv substring ILIKE (ADR-007) —
funksional FTS GIN indeks yo'q, shuning uchun sxema hech qanday Postgres-only xususiyatsiz quriladi.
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
    # ADR-007: funksional FTS GIN indeks umuman yo'q (substring ILIKE qidiruv)
    assert "ix_mediacontent_fts" not in idx
