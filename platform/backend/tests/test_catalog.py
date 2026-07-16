"""Catalog + Search module — endpoint logic over an in-memory CORE schema.

Calls the route coroutines directly (passing a core session + user), seeding core MediaContent. Verifies
browse/search/random/by-code/detail read correctly from core (ADR-006 Catalog module consumes core).
"""

import asyncio

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.models import User
from app.routers.catalog import (
    browse_catalog,
    get_by_code,
    get_content_detail,
    random_content,
    search_catalog,
)
from core.db.models import Base as CoreBase
from core.db.models.enums import MovieFileType
from core.db.models.media import Episode, MediaFile, Movie, Series

USER = User(id=1, telegram_id=1, username="u")


async def _seed(db: AsyncSession):
    movie = Movie(numeric_id=100, title="Avengers Endgame", description="superhero finale", rating=9.0)
    series = Series(numeric_id=200, title="Loki", description="time variance")
    db.add_all([movie, series])
    await db.flush()
    db.add(MediaFile(telegram_file_id="mf1", file_type=MovieFileType.VIDEO, mediacontent_id=movie.id))
    db.add(
        Episode(
            series_content_id=series.id,
            season_number=1,
            episode_number=1,
            title="Glorious Purpose",
            telegram_file_id="tg-ep1",
            file_type=MovieFileType.VIDEO,
        )
    )
    await db.commit()
    return movie, series


async def _flow():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(CoreBase.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as db:
        movie, series = await _seed(db)

        # browse: both items, honest has_more
        page = await browse_catalog(
            content_type=None,
            genre=None,
            release_year=None,
            country=None,
            min_rating=None,
            sort_by=None,
            sort_order="desc",
            limit=20,
            offset=0,
            core_db=db,
            current_user=USER,
        )
        assert {i.numeric_id for i in page.items} == {100, 200}
        assert page.has_more is False

        # browse with limit=1 -> has_more True
        page1 = await browse_catalog(
            content_type=None,
            genre=None,
            release_year=None,
            country=None,
            min_rating=None,
            sort_by=None,
            sort_order="desc",
            limit=1,
            offset=0,
            core_db=db,
            current_user=USER,
        )
        assert len(page1.items) == 1 and page1.has_more is True

        # search: partial substring 'aven' finds 'Avengers' (ADR-007 parity)
        s = await search_catalog(q="aven", content_type=None, limit=20, offset=0, core_db=db, current_user=USER)
        assert [i.numeric_id for i in s.items] == [100]

        # by-code detail: movie 100, with its media file
        detail = await get_by_code(100, core_db=db, current_user=USER)
        assert detail.numeric_id == 100 and detail.content_type == "movie"
        assert [f.telegram_file_id for f in detail.media_files] == ["mf1"]

        # detail by id: series with its episode
        sdetail = await get_content_detail(series.id, core_db=db, current_user=USER)
        assert sdetail.content_type == "series"
        assert [e.episode_number for e in sdetail.episodes] == [1]

        # random returns one of the seeded items
        r = await random_content(core_db=db, current_user=USER)
        assert r.numeric_id in {100, 200}
    await engine.dispose()


async def _flow_empty_random():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(CoreBase.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as db:
        with pytest.raises(HTTPException) as ei:
            await random_content(core_db=db, current_user=USER)
        assert ei.value.status_code == 404
    await engine.dispose()


def test_catalog_browse_search_detail():
    asyncio.run(_flow())


def test_catalog_random_empty_404():
    asyncio.run(_flow_empty_random())
