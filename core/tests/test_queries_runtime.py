"""DB-agnostic runtime: find/watch queries execute on SQLite (dialect-explicit search → ILIKE)."""

import asyncio

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from core.db.models import Base
from core.db.models.media import Movie
from core.db.queries.media_queries import (
    get_media_content_by_numeric_id,
    search_media_content_by_title,
)


def _sessionmaker() -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(
        "sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _flow() -> None:
    engine, Session = _sessionmaker()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with Session() as db:
        db.add(
            Movie(
                numeric_id=12345, title="Kalaxari tuzog'i", description="sahro", is_published=True
            )
        )
        db.add(Movie(numeric_id=67890, title="Boshqa film", description="test", is_published=True))
        await db.commit()

        # find by numeric-code
        found = await get_media_content_by_numeric_id(db, 12345)
        assert found is not None and found.title == "Kalaxari tuzog'i"

        # title search on SQLite -> ILIKE branch (no exception fallback)
        results = await search_media_content_by_title(db, "kalaxari")
        assert len(results) == 1 and results[0].numeric_id == 12345

        # filter + no-match
        assert await search_media_content_by_title(db, "yo'q-bunday-film") == []
    await engine.dispose()


def test_find_and_search_on_sqlite() -> None:
    asyncio.run(_flow())
