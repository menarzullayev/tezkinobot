"""Admin Panel — RBAC dependency + catalog content management (create/update/publish/delete) over core."""

import asyncio

import pytest
from core.db.models import Base as CoreBase
from core.db.models.media import Movie
from core.db.queries.admin_queries import _clean_fields
from core.db.queries.media_queries import get_all_media_content, get_media_content_by_id
from core.schemas.content import MediaContentCreate, MediaContentUpdate
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from core.db.models.media import Series
from app.presentation.api.deps import admin_auth
from app.modules.catalog.presentation.admin_catalog import (
    admin_create,
    admin_delete,
    admin_list,
    admin_set_published,
    admin_update,
)


# ---- mass-assignment defense (security review): DTO extra=forbid + core-layer allowlist ----
def test_mass_assignment_defense():
    # unknown / privileged fields are rejected at the DTO boundary (extra="forbid")
    with pytest.raises(ValidationError):
        MediaContentCreate.model_validate({"content_type": "movie", "numeric_id": 1, "title": "X", "created_by": 999})
    # field bounds enforced (numeric_id >= 1)
    with pytest.raises(ValidationError):
        MediaContentCreate(content_type="movie", numeric_id=0, title="X")
    # even a RAW dict into the core write layer drops PK/discriminator/audit/relationships
    cleaned = _clean_fields(
        Movie,
        {"title": "T", "id": 5, "created_by": 999, "content_type": "series", "episodes": [], "updated_at": "x"},
    )
    assert cleaned == {"title": "T"}


# ---- RBAC dependency (constant-time admin token, fail-closed) ----
def test_require_admin(monkeypatch):
    monkeypatch.setattr(admin_auth.settings, "admin_token", "secret-admin")
    with pytest.raises(HTTPException) as e_none:
        admin_auth.require_admin(authorization=None)
    assert e_none.value.status_code == 403
    with pytest.raises(HTTPException):
        admin_auth.require_admin(authorization="Bearer wrong")
    admin_auth.require_admin(authorization="Bearer secret-admin")  # correct -> no raise
    # fail-closed when unset
    monkeypatch.setattr(admin_auth.settings, "admin_token", "")
    with pytest.raises(HTTPException):
        admin_auth.require_admin(authorization="Bearer anything")


# ---- CRUD over core, incl. draft->publish visibility in the public query ----
async def _flow():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(CoreBase.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as db:
        # create a DRAFT movie
        created = await admin_create(
            MediaContentCreate(content_type="movie", numeric_id=500, title="New Film", is_published=False),
            core_db=db,
        )
        assert created.numeric_id == 500 and created.content_type == "movie"
        cid = created.id

        # admin_list sees the draft; the PUBLIC (published-only) query does not
        assert 500 in {x.numeric_id for x in await admin_list(limit=50, offset=0, core_db=db)}
        assert 500 not in {x.numeric_id for x in await get_all_media_content(db)}

        # publish -> now visible publicly
        await admin_set_published(cid, published=True, core_db=db)
        assert 500 in {x.numeric_id for x in await get_all_media_content(db)}

        # update a field
        upd = await admin_update(cid, MediaContentUpdate(title="Renamed", genre="drama"), core_db=db)
        assert upd.title == "Renamed" and upd.genre == "drama"

        # subclass field routed to the right class (Series.season_count)
        series = await admin_create(
            MediaContentCreate(content_type="series", numeric_id=600, title="Show", season_count=3, is_published=True),
            core_db=db,
        )
        fetched = await get_media_content_by_id(db, series.id, include_unpublished=True)
        assert fetched is not None
        assert isinstance(fetched, Series) and fetched.season_count == 3

        # duplicate numeric_id -> 409
        with pytest.raises(HTTPException) as dup:
            await admin_create(MediaContentCreate(content_type="movie", numeric_id=500, title="Dup"), core_db=db)
        assert dup.value.status_code == 409

        # delete -> gone
        await admin_delete(cid, core_db=db)
        assert await get_media_content_by_id(db, cid, include_unpublished=True) is None

        # delete missing -> 404
        with pytest.raises(HTTPException) as nf:
            await admin_delete(999999, core_db=db)
        assert nf.value.status_code == 404
    await engine.dispose()


def test_admin_catalog_crud():
    asyncio.run(_flow())


# ---- ADR-024: reel code admin (list + attach custom vanity code) ----


def test_admin_custom_codes(monkeypatch):
    """Admins attach vanity codes (TITANIK); a pure-digit one is rejected, a taken one 409s."""
    from core.db.models.enums import MediaContentType
    from core.services import code_mint
    from fastapi import HTTPException

    from app.modules.catalog.presentation.admin_catalog import CustomCodeCreate, admin_add_custom_code, admin_list_codes

    async def _flow():
        engine = create_async_engine(
            "sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        async with engine.begin() as conn:
            await conn.run_sync(CoreBase.metadata.create_all)
        Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        async with Session() as db:
            db.add(Movie(id=1, content_type=MediaContentType.MOVIE, numeric_id=42, title="Titanik"))
            await db.commit()
            await code_mint.mint_all_platforms(db, 1)
            await db.commit()

            ok = await admin_add_custom_code(1, CustomCodeCreate(code="TITANIK"), core_db=db)
            with pytest.raises(HTTPException) as digit:
                await admin_add_custom_code(1, CustomCodeCreate(code="12345"), core_db=db)
            with pytest.raises(HTTPException) as taken:
                await admin_add_custom_code(1, CustomCodeCreate(code="TITANIK"), core_db=db)

            rows = await admin_list_codes(1, core_db=db)
        await engine.dispose()
        return ok, digit.value.status_code, taken.value.status_code, rows

    ok, digit_status, taken_status, rows = asyncio.run(_flow())
    assert ok.code == "TITANIK" and ok.is_custom is True
    assert digit_status == 422, "a pure-digit custom code must be rejected"
    assert taken_status == 409, "an already-taken code must 409, not silently overwrite"
    # 6 auto codes + 1 custom
    assert len([r for r in rows if not r.is_custom]) == 6
    assert any(r.code == "TITANIK" and r.is_custom for r in rows)
