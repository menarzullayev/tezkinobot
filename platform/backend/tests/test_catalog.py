"""Catalog + Search module — endpoint logic over an in-memory CORE schema.

Calls the route coroutines directly (passing a core session + a platform session), seeding core MediaContent.
Verifies browse/search/random/by-code/detail, the published-only rule (drafts hidden), 400/404 edges, and the
ADR-012 A1 streaming bridge (`is_watchable`/`watch_id` resolved via a platform-store PublicTitle lookup).
"""

import asyncio

import pytest
from core.db.models import Base as CoreBase
from core.db.models.enums import MovieFileType
from core.db.models.media import Episode, MediaFile, Movie, Series
from core.services import code_mint
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.infrastructure.database import Base as PlatformBase
from app.infrastructure.models import PublicTitle
from app.modules.catalog.presentation.catalog import (
    browse_catalog,
    get_by_code,
    get_content_detail,
    random_content,
    search_catalog,
)


async def _seed(db: AsyncSession) -> tuple[Movie, Series, Movie]:
    movie = Movie(
        numeric_id=100,
        title="Avengers Endgame",
        description="superhero finale",
        genre="action",
        rating=9.0,
        poster_url="https://asilmedia.org/uploads/mini/avengers.webp",
        is_published=True,
    )
    series = Series(numeric_id=200, title="Loki", description="time variance", is_published=True)
    draft = Movie(numeric_id=999, title="Secret Draft Movie", description="unreleased", is_published=False)
    db.add_all([movie, series, draft])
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
    return movie, series, draft


async def _new_db():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(CoreBase.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _new_platform_db():
    """Separate in-memory PLATFORM store (PublicTitle lives here) — the bridge crosses the two stores."""
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(PlatformBase.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _browse(db, **kw):
    defaults = {
        "content_type": None,
        "genre": None,
        "release_year": None,
        "country": None,
        "language": None,
        "min_rating": None,
        "sort_by": None,
        "sort_order": "desc",
        "limit": 20,
        "offset": 0,
        "core_db": db,
    }
    defaults.update(kw)
    return await browse_catalog(**defaults)


async def _search(db, **kw):
    defaults = {
        "q": "",
        "content_type": None,
        "genre": None,
        "release_year": None,
        "country": None,
        "language": None,
        "min_rating": None,
        "sort_by": None,
        "sort_order": "desc",
        "limit": 20,
        "offset": 0,
        "core_db": db,
    }
    defaults.update(kw)
    return await search_catalog(**defaults)


async def _flow():
    engine, Session = await _new_db()
    pengine, PSession = await _new_platform_db()
    async with Session() as db, PSession() as pdb:
        _movie, series, _draft = await _seed(db)

        # browse: only PUBLISHED items (draft 999 hidden), honest has_more
        page = await _browse(db)
        assert {i.numeric_id for i in page.items} == {100, 200}
        assert page.has_more is False

        # browse limit=1 -> has_more True
        page1 = await _browse(db, limit=1)
        assert len(page1.items) == 1 and page1.has_more is True

        # list DTO must NOT leak raw watch-source ids
        assert (
            not hasattr(page.items[0], "telegram_file_id") or getattr(page.items[0], "telegram_file_id", None) is None
        )

        # public poster image URL surfaces on the browse DTO (display metadata, safe to expose)
        movie_item = next(i for i in page.items if i.numeric_id == 100)
        assert movie_item.poster_url == "https://asilmedia.org/uploads/mini/avengers.webp"
        assert "telegram_file_id" not in movie_item.model_dump()

        # search: partial substring 'aven' finds published 'Avengers' (bare ?q= unchanged)
        s = await _search(db, q="aven")
        assert [i.numeric_id for i in s.items] == [100]

        # search for the DRAFT title returns nothing (published-only)
        s2 = await _search(db, q="Secret Draft")
        assert s2.items == []

        # LIKE wildcard in q must be escaped (a literal '%' should not match everything)
        s3 = await _search(db, q="%")
        assert s3.items == []

        # 'a' matches the movie (title) and the series (description 'time variance') -> both surface
        s_all = await _search(db, q="a")
        assert {i.numeric_id for i in s_all.items} == {100, 200}

        # content_type filter narrows the same query to movies only
        s_movie = await _search(db, q="a", content_type="movie")
        assert {i.numeric_id for i in s_movie.items} == {100}

        # genre filter (mirrors browse) narrows to the action movie
        s_genre = await _search(db, q="a", genre="action")
        assert {i.numeric_id for i in s_genre.items} == {100}

        # by-code detail: movie 100 with its media file
        detail = await get_by_code(100, core_db=db, db=pdb)
        assert detail.numeric_id == 100 and detail.content_type == "movie"
        # poster image URL also surfaces on the full detail DTO
        assert detail.poster_url == "https://asilmedia.org/uploads/mini/avengers.webp"
        # media file surfaced as metadata (id/file_type), but the raw watch-source handle must NOT leak on the
        # public detail (ADR-009 public catalog; watch resolves the source server-side via the ticket path).
        assert len(detail.media_files) == 1 and detail.media_files[0].file_type == "video"
        assert not any(hasattr(f, "telegram_file_id") for f in detail.media_files)
        assert not any(hasattr(e, "telegram_file_id") for e in detail.episodes)
        # no custom_code + no PublicTitle -> ADR-012 bridge fields default off (unchanged behavior)
        assert detail.is_watchable is False and detail.watch_id is None

        # by-code for a DRAFT -> 404 (published-only)
        with pytest.raises(HTTPException) as e404:
            await get_by_code(999, core_db=db, db=pdb)
        assert e404.value.status_code == 404

        # detail by id: series with its episode
        sdetail = await get_content_detail(series.id, core_db=db, db=pdb)
        assert sdetail.content_type == "series"
        assert [e.episode_number for e in sdetail.episodes] == [1]
        assert sdetail.is_watchable is False and sdetail.watch_id is None

        # not-found detail -> 404
        with pytest.raises(HTTPException) as e2:
            await get_content_detail(123456, core_db=db, db=pdb)
        assert e2.value.status_code == 404

        # invalid + base-type content_type -> 400
        for bad in ("banana", "mediacontent"):
            with pytest.raises(HTTPException) as e3:
                await _browse(db, content_type=bad)
            assert e3.value.status_code == 400

        # random returns a PUBLISHED item (never the draft)
        r = await random_content(core_db=db)
        assert r.numeric_id in {100, 200}
    await engine.dispose()
    await pengine.dispose()


async def _flow_empty_random():
    engine, Session = await _new_db()
    async with Session() as db:
        with pytest.raises(HTTPException) as ei:
            await random_content(core_db=db)
        assert ei.value.status_code == 404
    await engine.dispose()


async def _flow_bridge():
    """ADR-012 A1: catalog film ↔ streamable PublicTitle bridge (cross-store, resolved on the detail page)."""
    engine, Session = await _new_db()
    pengine, PSession = await _new_platform_db()
    async with Session() as db, PSession() as pdb:
        # core catalog films with varying custom_code
        watchable = Movie(numeric_id=300, title="Watchable", custom_code="x", is_published=True)
        null_msg = Movie(numeric_id=301, title="Seeded no message", custom_code="y", is_published=True)
        no_code = Movie(numeric_id=302, title="No custom code", is_published=True)
        unmatched = Movie(numeric_id=303, title="No PublicTitle", custom_code="z", is_published=True)
        # ADR-013 hybrid serving: proxy-sourced films (no storage message, a stream_url instead)
        proxy_ok = Movie(numeric_id=304, title="Proxy Watchable", custom_code="p", is_published=True)
        proxy_nourl = Movie(numeric_id=305, title="Proxy no url", custom_code="q", is_published=True)
        # ADR-013 Faza 2 takedown: a film whose PublicTitle was SUSPENDED (is_active=False) by a copyright hide
        suspended = Movie(numeric_id=306, title="Suspended", custom_code="s", is_published=True)
        db.add_all([watchable, null_msg, no_code, unmatched, proxy_ok, proxy_nourl, suspended])
        await db.commit()
        watchable_id = watchable.id

        # platform PublicTitles: 'x' is streamable (telegram storage message), 'y' is not (NULL message);
        # 'p' is a proxy source with a stream_url (streamable, no channel message); 'q' is a proxy row missing
        # its URL (NOT streamable); 's' is otherwise-streamable but SUSPENDED (is_active=False → not watchable).
        pdb.add(PublicTitle(tezkino_id="x", channel_message_id=5))
        pdb.add(PublicTitle(tezkino_id="y", channel_message_id=None))
        pdb.add(PublicTitle(tezkino_id="p", source_type="proxy", stream_url="https://cdn.example/p.mp4"))
        pdb.add(PublicTitle(tezkino_id="q", source_type="proxy", stream_url=None))
        pdb.add(PublicTitle(tezkino_id="s", channel_message_id=7, is_active=False))
        await pdb.commit()

        # watchable: custom_code 'x' -> telegram PublicTitle with channel_message_id -> True, watch_id ==
        # tezkino_id, source_type defaults to 'telegram'
        d = await get_by_code(300, core_db=db, db=pdb)
        assert d.is_watchable is True and d.watch_id == "x" and d.source_type == "telegram"

        # same resolution on the by-id detail path
        d_by_id = await get_content_detail(watchable_id, core_db=db, db=pdb)
        assert d_by_id.is_watchable is True and d_by_id.watch_id == "x"

        # PublicTitle exists but channel_message_id IS NULL (not streamable) -> not watchable
        d_nullmsg = await get_by_code(301, core_db=db, db=pdb)
        assert d_nullmsg.is_watchable is False and d_nullmsg.watch_id is None

        # film has no custom_code -> never watchable (no id to bridge on)
        d_nocode = await get_by_code(302, core_db=db, db=pdb)
        assert d_nocode.is_watchable is False and d_nocode.watch_id is None

        # custom_code 'z' but no PublicTitle row at all -> not watchable
        d_unmatched = await get_by_code(303, core_db=db, db=pdb)
        assert d_unmatched.is_watchable is False and d_unmatched.watch_id is None

        # ADR-013: proxy source with a stream_url (no storage message) -> watchable, source_type='proxy'.
        # The public DTO must NOT leak the raw stream_url (it resolves server-side after the ticket gate).
        d_proxy = await get_by_code(304, core_db=db, db=pdb)
        assert d_proxy.is_watchable is True and d_proxy.watch_id == "p" and d_proxy.source_type == "proxy"
        assert not hasattr(d_proxy, "stream_url")

        # ADR-013: proxy row missing its stream_url -> NOT streamable -> not watchable
        d_proxy_nourl = await get_by_code(305, core_db=db, db=pdb)
        assert d_proxy_nourl.is_watchable is False and d_proxy_nourl.watch_id is None

        # ADR-013 Faza 2: an otherwise-streamable row that was SUSPENDED (is_active=False, copyright hide) is
        # NOT watchable — consistent with /v1/ticket + /v1/play 404ing on it.
        d_suspended = await get_by_code(306, core_db=db, db=pdb)
        assert d_suspended.is_watchable is False and d_suspended.watch_id is None
    await engine.dispose()
    await pengine.dispose()


def test_catalog_browse_search_detail_published_only():
    asyncio.run(_flow())


def test_catalog_random_empty_404():
    asyncio.run(_flow_empty_random())


def test_catalog_streaming_bridge_watchability():
    asyncio.run(_flow_bridge())


async def _flow_direct_code():
    engine, Session = await _new_db()
    pengine, PSession = await _new_platform_db()
    async with Session() as db, PSession() as pdb:
        film = Movie(numeric_id=18427, title="POC", custom_code="as-18427", is_published=True)
        db.add(film)
        await db.commit()
        await code_mint.mint_all_platforms(db, film.id)
        await db.commit()
        pdb.add(PublicTitle(tezkino_id="as-18427", source_type="proxy", stream_url="https://cdn/x.mp4"))
        await pdb.commit()
        detail = await get_by_code(18427, core_db=db, db=pdb)
        assert detail.direct_code is not None
        assert detail.direct_code.isdigit()
        assert detail.custom_code == "as-18427"
    await engine.dispose()
    await pengine.dispose()


def test_catalog_detail_surfaces_direct_code_after_mint():
    asyncio.run(_flow_direct_code())
