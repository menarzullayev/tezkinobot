"""DB-agnostic: core sxemasi SQLite'da ham create_all bo'ladi.

Owner qarori: DB moslashuvchan ishlasin. HOLAT (2026-07-20 portability audit): Postgres va SQLite —
**qo'llab-quvvatlanadi va CI'da test qilinadi**; MySQL — **niyat, kod emas** (async driver yo'q, CI yo'q,
`nulls_last()` MySQL sintaksisida mavjud emas). Bu test faqat SQLite'ni tegadi. Qidiruv substring ILIKE (ADR-007) —
funksional FTS GIN indeks yo'q, shuning uchun sxema hech qanday Postgres-only xususiyatsiz quriladi.
"""

import asyncio

from sqlalchemy import inspect
from sqlalchemy.engine.interfaces import ReflectedIndex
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


async def _create_all_sqlite() -> tuple[set[str], set[str]]:
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        tables = set(await conn.run_sync(lambda c: inspect(c).get_table_names()))
        indexes: list[ReflectedIndex] = await conn.run_sync(
            lambda c: inspect(c).get_indexes("mediacontent")
        )
    await engine.dispose()
    return tables, {str(i["name"]) for i in indexes if i["name"] is not None}


def test_core_schema_creates_on_sqlite() -> None:
    tables, idx = asyncio.run(_create_all_sqlite())
    assert tables >= IN_TABLES, f"missing tables on SQLite: {IN_TABLES - tables}"
    # ADR-007: funksional FTS GIN indeks umuman yo'q (substring ILIKE qidiruv)
    assert "ix_mediacontent_fts" not in idx
