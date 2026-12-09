"""Audit regressions: B (get_random dialect-safe on SQLite) + E (rating DESC sinks NULL-rated last)."""

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from core.db.models import Base
from core.db.models.media import Movie
from core.db.queries.media_queries import get_all_media_content, get_random_media_content


async def _flow() -> None:
    engine = create_async_engine(
        "sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as db:
        db.add(Movie(numeric_id=1, title="Rated", description="x", rating=9.5, is_published=True))
        db.add(
            Movie(numeric_id=2, title="Unrated", description="y", is_published=True)
        )  # rating NULL
        await db.commit()

        # B: dialect-safe random must NOT raise TABLESAMPLE syntax error on SQLite, returns a real row
        r = await get_random_media_content(db)
        assert r is not None and r.numeric_id in (1, 2)

        # E: 'top rated' (rating desc) puts the 9.5 title before the unrated (NULL) one
        rows = await get_all_media_content(db, sort_by="rating", sort_order="desc")
        assert [x.numeric_id for x in rows] == [1, 2]

    await engine.dispose()


def test_random_and_rating_sort_on_sqlite() -> None:
    asyncio.run(_flow())
