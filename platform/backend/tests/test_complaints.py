"""Notice-and-takedown API — public submit + admin review/takedown (ADR-013 Faza 2 / BUSINESS.md §18.9).

Mounts ONLY the complaint routers on a throwaway FastAPI app and drives them via ``httpx`` (ASGI transport),
overriding BOTH stores: ``get_db`` -> an in-memory platform SQLite (Complaint + PublicTitle) and ``get_core_db``
-> a SEPARATE in-memory core SQLite (MediaContent). This exercises the real cross-store wiring — the takedown
action resolving a film in the core store by numeric_id and reaching the core write layer — without importing the
heavy ``app.main`` (Telegram/bot).

Style follows the platform tests: ``async def _flow()`` helpers + sync ``def test_*(): asyncio.run(_flow())``.
Functional flows disable the shared rate limiter so token state can't leak across tests; the dedicated rate-limit
test resets the limiter storage and exercises the 429.
"""

from typing import cast
import asyncio

import httpx
import pytest
from core.db.models import Base as CoreBase
from core.db.models.media import Movie
from core.db.queries.media_queries import get_media_content_by_numeric_id
from fastapi import FastAPI
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.types import ExceptionHandler
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.presentation.api.deps import admin_auth
from app.infrastructure.core_store import get_core_db
from app.infrastructure.database import Base as PlatformBase
from app.infrastructure.database import get_db
from app.infrastructure.models import Complaint, PublicTitle
from app.modules.access_entitlement.infrastructure.public_titles import get_public_title
from app.presentation.api import complaints as complaints_module
from app.presentation.api.complaints import admin_router, limiter, router, submit_complaint

ADMIN_TOKEN = "test-admin-token"  # noqa: S105
AUTH = {"Authorization": f"Bearer {ADMIN_TOKEN}"}


async def _new_engine(base):
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(base.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def _make_app(
    platform_session: async_sessionmaker[AsyncSession], core_session: async_sessionmaker[AsyncSession]
) -> FastAPI:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.include_router(admin_router, prefix="/api")
    # Register the slowapi handler so an exceeded limit surfaces as 429 (not a 500) when the limiter is enabled.
    app.state.limiter = limiter
    # slowapi's handler is typed for RateLimitExceeded; Starlette's stub takes a generic Exception handler
    app.add_exception_handler(RateLimitExceeded, cast(ExceptionHandler, _rate_limit_exceeded_handler))

    async def _override_get_db():
        async with platform_session() as session:
            yield session

    async def _override_get_core_db():
        async with core_session() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_core_db] = _override_get_core_db
    return app


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def _seed_movie(
    core_session: async_sessionmaker[AsyncSession], *, numeric_id: int, published: bool, custom_code: str | None = None
) -> int:
    async with core_session() as db:
        movie = Movie(
            numeric_id=numeric_id, title=f"Film {numeric_id}", is_published=published, custom_code=custom_code
        )
        db.add(movie)
        await db.commit()
        await db.refresh(movie)
        return movie.id


# ----------------------------------------------------------------------------- public submit


async def _flow_submit():
    p_engine, P = await _new_engine(PlatformBase)
    c_engine, C = await _new_engine(CoreBase)
    app = _make_app(P, C)
    async with _client(app) as client:
        # named reporter -> 200 + a persisted open Complaint. numeric_id need NOT exist in the catalog (no leak).
        r = await client.post("/api/complaints", json={"numeric_id": 4242, "reason": "copyright", "reporter_ref": 777})
        assert r.status_code == 200, r.text
        assert r.json() == {"status": "received"}

        # anonymous (no reporter_ref) works
        anon = await client.post("/api/complaints", json={"numeric_id": 4242, "reason": "not licensed"})
        assert anon.status_code == 200, anon.text

        async with P() as db:
            rows = (await db.execute(select(Complaint).order_by(Complaint.id))).scalars().all()
        assert len(rows) == 2
        assert all(c.status == "open" and c.action_taken is None and c.reviewed_at is None for c in rows)
        assert rows[0].numeric_id == 4242 and rows[0].reporter_ref == 777
        assert rows[1].reporter_ref is None  # anonymous persisted as NULL

        # empty reason -> 422 (Field min_length)
        empty = await client.post("/api/complaints", json={"numeric_id": 1, "reason": ""})
        assert empty.status_code == 422, empty.text

        # whitespace-only reason -> 400 (endpoint strips then rejects)
        blank = await client.post("/api/complaints", json={"numeric_id": 1, "reason": "   "})
        assert blank.status_code == 400, blank.text

        # unknown/privileged field -> 422 (extra="forbid", can't set status)
        extra = await client.post("/api/complaints", json={"numeric_id": 1, "reason": "x", "status": "actioned"})
        assert extra.status_code == 422, extra.text
    await p_engine.dispose()
    await c_engine.dispose()


# ----------------------------------------------------------------------------- admin: list + auth


async def _flow_admin_list():
    p_engine, P = await _new_engine(PlatformBase)
    c_engine, C = await _new_engine(CoreBase)
    app = _make_app(P, C)
    async with P() as db:
        db.add_all(
            [
                Complaint(numeric_id=100, reason="a", status="open"),
                Complaint(numeric_id=100, reason="b", status="open"),  # same film -> count 2
                Complaint(numeric_id=200, reason="c", status="dismissed"),
            ]
        )
        await db.commit()

    async with _client(app) as client:
        r = await client.get("/api/admin/complaints", headers=AUTH)
        assert r.status_code == 200, r.text
        rows = r.json()
        assert len(rows) == 3
        # newest-first (last inserted id first)
        assert [x["numeric_id"] for x in rows] == [200, 100, 100]
        by_film = {x["id"]: x["film_complaint_count"] for x in rows}
        # both numeric_id=100 rows report a per-film count of 2; the 200 row reports 1
        counts_for_100 = [x["film_complaint_count"] for x in rows if x["numeric_id"] == 100]
        assert counts_for_100 == [2, 2]
        assert [x["film_complaint_count"] for x in rows if x["numeric_id"] == 200] == [1]
        assert by_film  # sanity

        # status filter
        open_only = (await client.get("/api/admin/complaints", headers=AUTH, params={"status": "open"})).json()
        assert {x["numeric_id"] for x in open_only} == {100}
        assert len(open_only) == 2

        # bounds enforced
        assert (await client.get("/api/admin/complaints", headers=AUTH, params={"limit": 0})).status_code == 422

        # unauthenticated -> 403 (require_admin fail-closed)
        assert (await client.get("/api/admin/complaints")).status_code == 403
        assert (await client.get("/api/admin/complaints", headers={"Authorization": "Bearer wrong"})).status_code == 403
    await p_engine.dispose()
    await c_engine.dispose()


# ----------------------------------------------------------------------------- admin: action (hide / delete / dismiss)


async def _flow_action_hide():
    p_engine, P = await _new_engine(PlatformBase)
    c_engine, C = await _new_engine(CoreBase)
    app = _make_app(P, C)
    # film with a custom_code + a matching serving row (A1 bridge: tezkino_id == custom_code). A copyright hide
    # must suspend BOTH: unpublish from BROWSE (is_published) AND stop SERVING (PublicTitle.is_active).
    await _seed_movie(C, numeric_id=555, published=True, custom_code="film-555")
    async with P() as db:
        db.add(Complaint(numeric_id=555, reason="dmca", status="open"))
        db.add(PublicTitle(tezkino_id="film-555", channel_message_id=42, source_type="telegram"))
        await db.commit()

    async with _client(app) as client:
        r = await client.post("/api/admin/complaints/1/action", headers=AUTH, json={"action": "hide"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "actioned" and body["action_taken"] == "hidden" and body["reviewed_at"] is not None

    # the film's MediaContent.is_published flipped to False in the core store (left BROWSE)
    async with C() as core:
        assert await get_media_content_by_numeric_id(core, 555, include_unpublished=False) is None  # hidden
        still = await get_media_content_by_numeric_id(core, 555, include_unpublished=True)
        assert still is not None and still.is_published is False

    # AND the matching PublicTitle is now SUSPENDED (is_active=False) → serving stopped. The row still exists
    # (hide, not delete), but the serving-path lookup filters it: get_public_title -> None is exactly the
    # condition under which POST /v1/ticket (and GET /v1/play) 404 for "film-555".
    async with P() as db:
        raw = (await db.execute(select(PublicTitle).where(PublicTitle.tezkino_id == "film-555"))).scalar_one_or_none()
        assert raw is not None and raw.is_active is False
        assert await get_public_title(db, "film-555") is None  # serving lookup filters suspended -> ticket 404
    await p_engine.dispose()
    await c_engine.dispose()


async def _flow_action_delete():
    p_engine, P = await _new_engine(PlatformBase)
    c_engine, C = await _new_engine(CoreBase)
    app = _make_app(P, C)
    await _seed_movie(C, numeric_id=666, published=True, custom_code="film-666")
    async with P() as db:
        db.add(Complaint(numeric_id=666, reason="dmca", status="open"))
        # the matching serving row (A1 bridge: tezkino_id == custom_code) — a delete must remove it too
        db.add(PublicTitle(tezkino_id="film-666", channel_message_id=42, source_type="telegram"))
        await db.commit()

    async with _client(app) as client:
        r = await client.post("/api/admin/complaints/1/action", headers=AUTH, json={"action": "delete"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "actioned" and body["action_taken"] == "deleted"

    # MediaContent gone from the core store
    async with C() as core:
        assert await get_media_content_by_numeric_id(core, 666, include_unpublished=True) is None
    # matching PublicTitle serving row removed (no /v1/play hole)
    async with P() as db:
        assert (
            await db.execute(select(PublicTitle).where(PublicTitle.tezkino_id == "film-666"))
        ).scalar_one_or_none() is None
    await p_engine.dispose()
    await c_engine.dispose()


async def _flow_hide_then_delete_escalation():
    """Escalation: a film hidden earlier (PublicTitle suspended, is_active=False) is later DELETED. The delete
    must still remove the suspended serving row — the admin lookup is unfiltered, so no orphan streaming row
    survives a hide→delete sequence."""
    p_engine, P = await _new_engine(PlatformBase)
    c_engine, C = await _new_engine(CoreBase)
    app = _make_app(P, C)
    await _seed_movie(C, numeric_id=777, published=True, custom_code="film-777")
    async with P() as db:
        db.add(Complaint(numeric_id=777, reason="first", status="open"))  # id 1 -> hide
        db.add(Complaint(numeric_id=777, reason="escalate", status="open"))  # id 2 -> delete
        db.add(PublicTitle(tezkino_id="film-777", channel_message_id=42, source_type="telegram"))
        await db.commit()

    async with _client(app) as client:
        hide = await client.post("/api/admin/complaints/1/action", headers=AUTH, json={"action": "hide"})
        assert hide.status_code == 200 and hide.json()["action_taken"] == "hidden"
        # after hide the row is suspended (is_active=False) but still present
        async with P() as db:
            row = (
                await db.execute(select(PublicTitle).where(PublicTitle.tezkino_id == "film-777"))
            ).scalar_one_or_none()
            assert row is not None and row.is_active is False

        # now escalate to delete -> the suspended row must be removed too (unfiltered admin lookup)
        dele = await client.post("/api/admin/complaints/2/action", headers=AUTH, json={"action": "delete"})
        assert dele.status_code == 200 and dele.json()["action_taken"] == "deleted"

    async with P() as db:
        assert (
            await db.execute(select(PublicTitle).where(PublicTitle.tezkino_id == "film-777"))
        ).scalar_one_or_none() is None  # no orphan serving row left behind
    await p_engine.dispose()
    await c_engine.dispose()


async def _flow_action_dismiss_and_film_gone():
    p_engine, P = await _new_engine(PlatformBase)
    c_engine, C = await _new_engine(CoreBase)
    app = _make_app(P, C)
    await _seed_movie(C, numeric_id=888, published=True)
    async with P() as db:
        db.add(Complaint(numeric_id=888, reason="mistake", status="open"))  # id 1
        db.add(Complaint(numeric_id=999, reason="phantom", status="open"))  # id 2 -> film not in catalog
        await db.commit()

    async with _client(app) as client:
        # dismiss -> status dismissed, film unchanged
        r = await client.post("/api/admin/complaints/1/action", headers=AUTH, json={"action": "dismiss"})
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "dismissed" and r.json()["action_taken"] is None

        # film-already-gone: acting on a numeric_id with no catalog row still marks the complaint (graceful)
        gone = await client.post("/api/admin/complaints/2/action", headers=AUTH, json={"action": "delete"})
        assert gone.status_code == 200, gone.text
        assert gone.json()["status"] == "actioned" and gone.json()["action_taken"] == "deleted"

        # unknown complaint id -> 404
        nf = await client.post("/api/admin/complaints/424242/action", headers=AUTH, json={"action": "hide"})
        assert nf.status_code == 404, nf.text

        # bad action -> 422 (Literal); unauthenticated -> 403
        bad = await client.post("/api/admin/complaints/1/action", headers=AUTH, json={"action": "burn"})
        assert bad.status_code == 422, bad.text
        assert (await client.post("/api/admin/complaints/1/action", json={"action": "hide"})).status_code == 403

    # dismiss left the film published
    async with C() as core:
        film = await get_media_content_by_numeric_id(core, 888, include_unpublished=True)
        assert film is not None and film.is_published is True
    await p_engine.dispose()
    await c_engine.dispose()


# ----------------------------------------------------------------------------- rate limit


async def _flow_rate_limit():
    p_engine, P = await _new_engine(PlatformBase)
    c_engine, C = await _new_engine(CoreBase)
    app = _make_app(P, C)
    async with _client(app) as client:
        payload = {"numeric_id": 1, "reason": "spam-check"}
        codes = [(await client.post("/api/complaints", json=payload)).status_code for _ in range(11)]
    # 10/minute: the first ten pass, the eleventh is throttled
    assert codes[:10] == [200] * 10
    assert codes[10] == 429
    # the throttled request never reached the endpoint body -> exactly ten rows persisted
    async with P() as db:
        assert len((await db.execute(select(Complaint))).scalars().all()) == 10
    await p_engine.dispose()
    await c_engine.dispose()


# ----------------------------------------------------------------------------- pytest entrypoints


def test_submit_open_anonymous_and_validation(monkeypatch):
    # disable throttling for functional flows so shared limiter state can't leak across tests
    monkeypatch.setattr(limiter, "enabled", False)
    asyncio.run(_flow_submit())


def test_admin_list_filter_and_fail_closed(monkeypatch):
    monkeypatch.setattr(limiter, "enabled", False)
    monkeypatch.setattr(admin_auth.settings, "admin_token", ADMIN_TOKEN)
    asyncio.run(_flow_admin_list())


def test_action_hide_unpublishes_film(monkeypatch):
    monkeypatch.setattr(limiter, "enabled", False)
    monkeypatch.setattr(admin_auth.settings, "admin_token", ADMIN_TOKEN)
    asyncio.run(_flow_action_hide())


def test_action_hide_then_delete_removes_suspended_row(monkeypatch):
    monkeypatch.setattr(limiter, "enabled", False)
    monkeypatch.setattr(admin_auth.settings, "admin_token", ADMIN_TOKEN)
    asyncio.run(_flow_hide_then_delete_escalation())


def test_action_delete_removes_film_and_public_title(monkeypatch):
    monkeypatch.setattr(limiter, "enabled", False)
    monkeypatch.setattr(admin_auth.settings, "admin_token", ADMIN_TOKEN)
    asyncio.run(_flow_action_delete())


def test_action_dismiss_unknown_and_film_gone(monkeypatch):
    monkeypatch.setattr(limiter, "enabled", False)
    monkeypatch.setattr(admin_auth.settings, "admin_token", ADMIN_TOKEN)
    asyncio.run(_flow_action_dismiss_and_film_gone())


def test_submit_rate_limit_present_and_enforced():
    # introspection: the 10/minute limit is registered on the submit endpoint
    key = f"{submit_complaint.__module__}.{submit_complaint.__name__}"
    registered = complaints_module.limiter._route_limits.get(key)
    assert registered, "submit endpoint has no registered rate limit"
    assert str(registered[0].limit) == "10 per 1 minute"
    # exercise: reset shared storage then prove the 11th call is throttled
    limiter.enabled = True
    limiter._storage.reset()
    try:
        asyncio.run(_flow_rate_limit())
    finally:
        limiter._storage.reset()


# ----------------------------------------------------------------------------- direct unit assertions (no HTTP)


def test_dtos_forbid_extra_and_bound_reason():
    from app.presentation.api.complaints import ComplaintActionRequest, ComplaintCreate

    with pytest.raises(Exception):  # noqa: B017
        ComplaintCreate.model_validate({"numeric_id": 1, "reason": "x", "surprise": 1})  # extra="forbid"
    with pytest.raises(Exception):  # noqa: B017
        ComplaintCreate(numeric_id=1, reason="x" * 501)  # over the column bound
    with pytest.raises(Exception):  # noqa: B017
        ComplaintActionRequest(action="nope")  # Literal
    ok = ComplaintCreate(numeric_id=1, reason="ok")
    assert ok.reporter_ref is None  # anonymous default
