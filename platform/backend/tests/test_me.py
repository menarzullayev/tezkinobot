"""EP-2 — /api/me favorites + resume (server-side, cross-device).

Calls the route coroutines directly over an in-memory CORE schema, passing a verified `viewer` telegram_id
(bypassing the initData HMAC, which is covered by webapp_auth tests). Verifies the favorites/resume round-trip,
idempotency, content-not-found, and that `require_viewer` 401s without initData.
"""

import asyncio

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.routers.me import (
    FavoriteBody,
    ResumeBody,
    delete_favorite,
    get_favorites,
    get_resume_list,
    post_favorite,
    put_resume,
    require_viewer,
)
from core.db.models import Base as CoreBase
from core.db.models.media import Movie

VIEWER = 555_001


async def _new_core_db():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(CoreBase.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _seed_movie(db: AsyncSession) -> Movie:
    m = Movie(numeric_id=4242, title="Test Film", genre="Jangari", is_published=True)
    db.add(m)
    await db.commit()
    return m


async def _flow():
    engine, Session = await _new_core_db()
    async with Session() as db:
        movie = await _seed_movie(db)

        # favorites: empty → add → present → idempotent add → still 1 → delete → empty
        assert (await get_favorites(viewer=VIEWER, core_db=db))["items"] == []
        await post_favorite(FavoriteBody(content_id=movie.id), viewer=VIEWER, core_db=db)
        favs = (await get_favorites(viewer=VIEWER, core_db=db))["items"]
        assert len(favs) == 1 and favs[0]["numeric_id"] == 4242 and favs[0]["genre"] == "Jangari"
        # a light content item (no watch handle leaked)
        assert "telegram_file_id" not in favs[0]

        await post_favorite(FavoriteBody(content_id=movie.id), viewer=VIEWER, core_db=db)  # idempotent
        assert len(((await get_favorites(viewer=VIEWER, core_db=db))["items"])) == 1

        d = await delete_favorite(movie.id, viewer=VIEWER, core_db=db)
        assert d["removed"] is True
        assert (await get_favorites(viewer=VIEWER, core_db=db))["items"] == []
        # delete again → no-op
        assert (await delete_favorite(movie.id, viewer=VIEWER, core_db=db))["removed"] is False

        # resume: upsert position+duration → list → update position → reflects
        await put_resume(movie.id, ResumeBody(position_seconds=120, duration_seconds=600), viewer=VIEWER, core_db=db)
        res = (await get_resume_list(viewer=VIEWER, core_db=db))["items"]
        assert len(res) == 1 and res[0]["position_seconds"] == 120 and res[0]["duration_seconds"] == 600
        await put_resume(movie.id, ResumeBody(position_seconds=300), viewer=VIEWER, core_db=db)
        res2 = (await get_resume_list(viewer=VIEWER, core_db=db))["items"]
        assert res2[0]["position_seconds"] == 300 and res2[0]["duration_seconds"] == 600  # duration retained

        # content-not-found → 404 on write
        for call in (
            post_favorite(FavoriteBody(content_id=99999), viewer=VIEWER, core_db=db),
            put_resume(99999, ResumeBody(position_seconds=1), viewer=VIEWER, core_db=db),
        ):
            with pytest.raises(HTTPException) as exc:
                await call
            assert exc.value.status_code == 404

        # a DIFFERENT viewer sees none of the first viewer's state (per-user isolation)
        assert (await get_favorites(viewer=999_999, core_db=db))["items"] == []
        assert (await get_resume_list(viewer=999_999, core_db=db))["items"] == []
    await engine.dispose()


async def _flow_auth():
    # No initData → 401 (the only trusted identity is a verified Telegram id).
    with pytest.raises(HTTPException) as exc:
        await require_viewer(None)
    assert exc.value.status_code == 401
    with pytest.raises(HTTPException) as exc2:
        await require_viewer("garbage-not-signed")
    assert exc2.value.status_code == 401


def test_me_favorites_and_resume_roundtrip():
    asyncio.run(_flow())


def test_me_requires_verified_identity():
    asyncio.run(_flow_auth())
