"""EP-2 — /api/me favorites + resume + profiles (server-side, cross-device).

Calls the route coroutines directly over an in-memory CORE schema, passing a verified `viewer`
telegram_id (bypassing HMAC / cookie auth). Verifies favorites/resume round-trip with profile
scoping, profile CRUD/activate/limit, and that `require_viewer` 401s without credentials.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest
from core.db.models import Base as CoreBase
from core.db.models.media import Movie
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.presentation.api.me import (
    FavoriteBody,
    ProfileCreateBody,
    ProfilePatchBody,
    ResumeBody,
    delete_favorite,
    get_favorites,
    get_profiles,
    get_resume_list,
    post_activate_profile,
    post_favorite,
    post_profile,
    put_resume,
    remove_profile,
    require_viewer,
)

VIEWER = 555_001


async def _new_core_db():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(CoreBase.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _seed_movie(db: AsyncSession, numeric_id: int = 4242, title: str = "Test Film") -> Movie:
    m = Movie(numeric_id=numeric_id, title=title, genre="Jangari", is_published=True)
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
        assert "telegram_file_id" not in favs[0]

        await post_favorite(FavoriteBody(content_id=movie.id), viewer=VIEWER, core_db=db)  # idempotent
        assert len((await get_favorites(viewer=VIEWER, core_db=db))["items"]) == 1

        d = await delete_favorite(movie.id, viewer=VIEWER, core_db=db)
        assert d["removed"] is True
        assert (await get_favorites(viewer=VIEWER, core_db=db))["items"] == []
        assert (await delete_favorite(movie.id, viewer=VIEWER, core_db=db))["removed"] is False

        # resume: upsert position+duration → list → update position → reflects
        await put_resume(movie.id, ResumeBody(position_seconds=120, duration_seconds=600), viewer=VIEWER, core_db=db)
        res = (await get_resume_list(viewer=VIEWER, core_db=db))["items"]
        assert len(res) == 1 and res[0]["position_seconds"] == 120 and res[0]["duration_seconds"] == 600
        await put_resume(movie.id, ResumeBody(position_seconds=300), viewer=VIEWER, core_db=db)
        res2 = (await get_resume_list(viewer=VIEWER, core_db=db))["items"]
        assert res2[0]["position_seconds"] == 300 and res2[0]["duration_seconds"] == 600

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


async def _flow_profiles():
    engine, Session = await _new_core_db()
    async with Session() as db:
        movie = await _seed_movie(db)
        movie_b = await _seed_movie(db, numeric_id=4243, title="Other Film")

        # First GET creates a default profile
        payload = await get_profiles(viewer=VIEWER, core_db=db)
        assert len(payload["items"]) == 1
        assert payload["active_profile_id"] == payload["items"][0]["id"]
        p1 = payload["items"][0]["id"]

        await post_favorite(FavoriteBody(content_id=movie.id), viewer=VIEWER, core_db=db)
        assert len((await get_favorites(viewer=VIEWER, core_db=db))["items"]) == 1

        # Create second profile and activate — favorites are empty for the new profile
        created = await post_profile(ProfileCreateBody(name="Bolalar", color="#2a6f6a"), viewer=VIEWER, core_db=db)
        p2 = created["profile"]["id"]
        assert len(created["items"]) == 2
        await post_activate_profile(p2, viewer=VIEWER, core_db=db)
        assert (await get_favorites(viewer=VIEWER, core_db=db))["items"] == []

        await post_favorite(FavoriteBody(content_id=movie_b.id), viewer=VIEWER, core_db=db)
        assert len((await get_favorites(viewer=VIEWER, core_db=db))["items"]) == 1

        # Switch back — original favorite still there
        await post_activate_profile(p1, viewer=VIEWER, core_db=db)
        favs = (await get_favorites(viewer=VIEWER, core_db=db))["items"]
        assert len(favs) == 1 and favs[0]["numeric_id"] == 4242

        # Rename + duplicate name conflict
        renamed = await get_profiles(viewer=VIEWER, core_db=db)
        from app.presentation.api.me import patch_profile

        await patch_profile(p2, ProfilePatchBody(name="Kids"), viewer=VIEWER, core_db=db)
        with pytest.raises(HTTPException) as exc:
            await patch_profile(p2, ProfilePatchBody(name=renamed["items"][0]["name"]), viewer=VIEWER, core_db=db)
        assert exc.value.status_code == 409

        # Cannot delete last remaining after deleting one
        await remove_profile(p2, viewer=VIEWER, core_db=db)
        assert len((await get_profiles(viewer=VIEWER, core_db=db))["items"]) == 1
        with pytest.raises(HTTPException) as exc2:
            await remove_profile(p1, viewer=VIEWER, core_db=db)
        assert exc2.value.status_code == 409

        # Profile limit (max 5)
        for i in range(4):
            await post_profile(ProfileCreateBody(name=f"P{i + 2}"), viewer=VIEWER, core_db=db)
        with pytest.raises(HTTPException) as exc3:
            await post_profile(ProfileCreateBody(name="TooMany"), viewer=VIEWER, core_db=db)
        assert exc3.value.status_code == 409
        detail = exc3.value.detail
        assert isinstance(detail, dict)
        assert detail["error"] == "profile_limit"
    await engine.dispose()


async def _flow_auth():
    # No credentials → 401
    req = MagicMock()
    req.headers = {}
    req.cookies = {}
    db = AsyncMock()
    with pytest.raises(HTTPException) as exc:
        await require_viewer(request=req, x_telegram_init_data=None, db=db)
    assert exc.value.status_code == 401
    with pytest.raises(HTTPException) as exc2:
        await require_viewer(request=req, x_telegram_init_data="garbage-not-signed", db=db)
    assert exc2.value.status_code == 401


def test_me_favorites_and_resume_roundtrip():
    import asyncio

    asyncio.run(_flow())


def test_me_profiles_crud_and_scoping():
    import asyncio

    asyncio.run(_flow_profiles())


def test_me_require_viewer_rejects_anonymous():
    import asyncio

    asyncio.run(_flow_auth())
