"""Search backend: filter passthrough + deterministic relevance ordering (title > description-only).

Runs on SQLite (dialect-explicit ILIKE + CASE relevance rank) so dev/prod stay consistent (ADR-007).
Proves relevance dominates created_at DESC, filters narrow the set, published-only holds, LIKE metachars escaped.
"""

import asyncio
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from core.db.models import Base
from core.db.models.enums import MediaContentType
from core.db.models.media import Movie, Series
from core.db.queries.media_queries import search_media_content_by_title


async def _flow() -> None:
    engine = create_async_engine(
        "sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as db:
        # title-match created EARLIER; description-only match created LATER -> created_at DESC alone would
        # rank the description-only row first. Relevance must override and surface the title match first.
        title_hit = Movie(
            numeric_id=1,
            title="Action Hero",
            description="a calm epilogue",
            genre="thriller",
            is_published=True,
            created_at=datetime(2020, 1, 1, tzinfo=UTC),
        )
        desc_hit = Series(
            numeric_id=2,
            title="Quiet Drama",
            description="one big action scene",
            genre="drama",
            is_published=True,
            created_at=datetime(2020, 6, 1, tzinfo=UTC),
        )
        draft = Movie(
            numeric_id=3, title="Action Reserve", description="unreleased", is_published=False
        )  # title matches 'action' but DRAFT -> must never surface
        db.add_all([title_hit, desc_hit, draft])
        await db.commit()

        # relevance: title match (rank 0) before description-only match (rank 1), even though desc_hit is newer
        rows = await search_media_content_by_title(db, "action")
        assert [r.numeric_id for r in rows] == [1, 2]

        # published-only: the matching DRAFT (numeric_id 3) is excluded
        assert 3 not in {r.numeric_id for r in rows}

        # filter narrows: content_type=movie drops the series description-only hit
        movie_only = await search_media_content_by_title(
            db, "action", content_type=MediaContentType.MOVIE
        )
        assert [r.numeric_id for r in movie_only] == [1]

        # filter narrows: genre='drama' keeps only the drama (description-only) row
        drama_only = await search_media_content_by_title(db, "action", genre="drama")
        assert [r.numeric_id for r in drama_only] == [2]

        # LIKE metachars escaped: literal '%' matches nothing (not a wildcard)
        assert await search_media_content_by_title(db, "%") == []

    await engine.dispose()


def test_search_filters_and_relevance_on_sqlite() -> None:
    asyncio.run(_flow())
