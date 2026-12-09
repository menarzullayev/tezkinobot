"""Admin Promo CRUD API — HTTP-level tests over the ``promo_admin`` router (ADR-010 §18.1).

Mounts ONLY the ``promo_admin`` router on a throwaway FastAPI app, overrides ``get_db`` to an in-memory SQLite
(StaticPool, one shared connection) and sets a known ADMIN_TOKEN, then drives the endpoints via ``httpx``
``AsyncClient`` (ASGI transport). This exercises the full wiring — ``require_admin`` gating + real status codes
(200/400/403/404/409/422) — WITHOUT importing the heavy ``app.main`` (Telegram/bot). Redemptions are seeded
through the DOMAIN (``app.modules.access_entitlement.infrastructure.promo.redeem``) so the attribution counts assert real rows, not fixtures.

Style follows the platform tests: ``async def _flow()`` helpers + sync ``def test_*(): asyncio.run(_flow())``.
"""

import asyncio

import httpx
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.presentation.api.deps import admin_auth
from app.infrastructure.database import Base, get_db
from app.modules.access_entitlement.infrastructure.promo import PromoCode, create_promo_code, redeem
from app.modules.access_entitlement.domain.promo import PromoStatus
from app.presentation.api.promo_admin import router as promo_admin_router

ADMIN_TOKEN = "test-admin-token"  # noqa: S105
AUTH = {"Authorization": f"Bearer {ADMIN_TOKEN}"}


async def _new_db():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def _make_app(session_maker: async_sessionmaker[AsyncSession]) -> FastAPI:
    app = FastAPI()
    app.include_router(promo_admin_router, prefix="/api")

    async def _override_get_db():
        async with session_maker() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    return app


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


# ----------------------------------------------------------------------------- create


async def _flow_create():
    engine, Session = await _new_db()
    app = _make_app(Session)
    async with _client(app) as client:
        # create -> 200, normalized + persisted
        r = await client.post(
            "/api/admin/promo",
            headers=AUTH,
            json={
                "code": "reel38124",
                "content_id": 38124,
                "campaign": "reel_x",
                "source": "instagram",
                "max_uses": 5,
                "is_active": True,
            },
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["code"] == "REEL38124"  # trimmed + uppercased by the domain
        assert body["content_id"] == 38124 and body["uses_count"] == 0
        assert body["max_uses"] == 5 and body["is_active"] is True
        assert "id" in body and "created_at" in body
        # read DTO must NOT leak the ORM internals (relationships / audit columns)
        assert "redemptions" not in body and "updated_at" not in body

        async with Session() as db:
            row = (await db.execute(select(PromoCode).where(PromoCode.code == "REEL38124"))).scalar_one()
            assert row.campaign == "reel_x" and row.source == "instagram"

        # duplicate (case-insensitive) -> 409
        dup = await client.post("/api/admin/promo", headers=AUTH, json={"code": "REEL38124"})
        assert dup.status_code == 409, dup.text

        # bad max_uses (0) -> 400 (domain PromoCodeError, not a schema 422)
        bad_max = await client.post("/api/admin/promo", headers=AUTH, json={"code": "BADMAX", "max_uses": 0})
        assert bad_max.status_code == 400, bad_max.text

        # blank code (whitespace) -> 400 (domain rejects empty-after-trim)
        blank = await client.post("/api/admin/promo", headers=AUTH, json={"code": "   "})
        assert blank.status_code == 400, blank.text

        # missing code -> 422 (pydantic required field)
        missing = await client.post("/api/admin/promo", headers=AUTH, json={"campaign": "no_code"})
        assert missing.status_code == 422, missing.text

        # extra/privileged field -> 422 (ConfigDict extra="forbid", mass-assignment defense)
        extra = await client.post("/api/admin/promo", headers=AUTH, json={"code": "X1", "uses_count": 99})
        assert extra.status_code == 422, extra.text
    await engine.dispose()


# ----------------------------------------------------------------------------- auth (fail-closed)


async def _flow_auth_required():
    engine, Session = await _new_db()
    app = _make_app(Session)
    async with _client(app) as client:
        # no bearer -> 403
        none = await client.get("/api/admin/promo")
        assert none.status_code == 403, none.text
        # invalid bearer -> 403
        wrong = await client.get("/api/admin/promo", headers={"Authorization": "Bearer wrong"})
        assert wrong.status_code == 403, wrong.text
        # write path is gated too
        post = await client.post("/api/admin/promo", json={"code": "NOPE"})
        assert post.status_code == 403, post.text
        detail = await client.get("/api/admin/promo/whatever")
        assert detail.status_code == 403, detail.text
    await engine.dispose()


async def _flow_fail_closed_when_token_unset():
    engine, Session = await _new_db()
    app = _make_app(Session)
    async with _client(app) as client:
        # even a "valid-looking" bearer is denied when ADMIN_TOKEN is unset
        r = await client.get("/api/admin/promo", headers=AUTH)
        assert r.status_code == 403, r.text
    await engine.dispose()


# ----------------------------------------------------------------------------- list + counts + filters


async def _flow_list():
    engine, Session = await _new_db()
    app = _make_app(Session)
    async with Session() as db:
        await create_promo_code(db, code="ALPHA", campaign="camp1", content_id=10)
        await create_promo_code(db, code="BETA", campaign="camp2")
        await create_promo_code(db, code="GAMMA", campaign="camp1", is_active=False)
    # two distinct users redeem ALPHA via the domain -> uses_count 2, redemption_count 2
    async with Session() as db:
        await redeem(db, "ALPHA", user_ref=1)
        await redeem(db, "ALPHA", user_ref=2)

    async with _client(app) as client:
        r = await client.get("/api/admin/promo", headers=AUTH)
        assert r.status_code == 200, r.text
        rows = r.json()
        by_code = {x["code"]: x for x in rows}
        assert set(by_code) == {"ALPHA", "BETA", "GAMMA"}
        assert by_code["ALPHA"]["uses_count"] == 2
        assert by_code["ALPHA"]["redemption_count"] == 2
        assert by_code["BETA"]["redemption_count"] == 0
        # newest first (GAMMA inserted last)
        assert [x["code"] for x in rows] == ["GAMMA", "BETA", "ALPHA"]

        # active_only hides the disabled GAMMA
        active = (await client.get("/api/admin/promo", headers=AUTH, params={"active_only": "true"})).json()
        assert {x["code"] for x in active} == {"ALPHA", "BETA"}

        # campaign filter (exact match)
        camp1 = (await client.get("/api/admin/promo", headers=AUTH, params={"campaign": "camp1"})).json()
        assert {x["code"] for x in camp1} == {"ALPHA", "GAMMA"}

        # pagination: limit=1 pages walk distinct rows
        p0 = (await client.get("/api/admin/promo", headers=AUTH, params={"limit": 1, "offset": 0})).json()
        p1 = (await client.get("/api/admin/promo", headers=AUTH, params={"limit": 1, "offset": 1})).json()
        assert len(p0) == 1 and len(p1) == 1 and p0[0]["code"] != p1[0]["code"]

        # bounds enforced: limit=0 -> 422
        assert (await client.get("/api/admin/promo", headers=AUTH, params={"limit": 0})).status_code == 422
    await engine.dispose()


# ----------------------------------------------------------------------------- detail + redemptions


async def _flow_detail():
    engine, Session = await _new_db()
    app = _make_app(Session)
    async with Session() as db:
        await create_promo_code(db, code="DETAIL", content_id=50)
    async with Session() as db:
        await redeem(db, "DETAIL", user_ref=111, content_id=50)
        await redeem(db, "DETAIL", user_ref=222)  # content_id defaults to the code's routing target

    async with _client(app) as client:
        # case-insensitive path: 'detail' resolves 'DETAIL' (normalized like the domain)
        r = await client.get("/api/admin/promo/detail", headers=AUTH)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["code"] == "DETAIL"
        assert body["redemption_count"] == 2
        reds = body["redemptions"]
        by_user = {x["user_ref"]: x for x in reds}
        assert set(by_user) == {111, 222}
        assert by_user[111]["content_id"] == 50 and by_user[222]["content_id"] == 50
        assert all("redeemed_at" in x for x in reds)

        # unknown code -> 404
        assert (await client.get("/api/admin/promo/GHOST", headers=AUTH)).status_code == 404
    await engine.dispose()


# ----------------------------------------------------------------------------- toggle (soft disable)


async def _flow_toggle():
    engine, Session = await _new_db()
    app = _make_app(Session)
    async with Session() as db:
        await create_promo_code(db, code="TOGGLE", is_active=True)

    async with _client(app) as client:
        off = await client.patch("/api/admin/promo/toggle", headers=AUTH, json={"is_active": False})
        assert off.status_code == 200, off.text
        assert off.json()["is_active"] is False

        # unknown code -> 404
        nf = await client.patch("/api/admin/promo/GHOST", headers=AUTH, json={"is_active": False})
        assert nf.status_code == 404, nf.text

    # a disabled code now redeems as INACTIVE through the domain (soft disable is honored end-to-end)
    async with Session() as db:
        result = await redeem(db, "TOGGLE", user_ref=1)
        assert result.status is PromoStatus.INACTIVE and not result.ok
    await engine.dispose()


# ----------------------------------------------------------------------------- pytest entrypoints


def test_create_persist_duplicate_and_validation(monkeypatch):
    monkeypatch.setattr(admin_auth.settings, "admin_token", ADMIN_TOKEN)
    asyncio.run(_flow_create())


def test_auth_required_fail_closed(monkeypatch):
    monkeypatch.setattr(admin_auth.settings, "admin_token", ADMIN_TOKEN)
    asyncio.run(_flow_auth_required())


def test_fail_closed_when_admin_token_unset(monkeypatch):
    monkeypatch.setattr(admin_auth.settings, "admin_token", "")
    asyncio.run(_flow_fail_closed_when_token_unset())


def test_list_with_counts_filters_and_pagination(monkeypatch):
    monkeypatch.setattr(admin_auth.settings, "admin_token", ADMIN_TOKEN)
    asyncio.run(_flow_list())


def test_detail_with_redemptions_and_404(monkeypatch):
    monkeypatch.setattr(admin_auth.settings, "admin_token", ADMIN_TOKEN)
    asyncio.run(_flow_detail())


def test_toggle_soft_disable_then_inactive_redeem(monkeypatch):
    monkeypatch.setattr(admin_auth.settings, "admin_token", ADMIN_TOKEN)
    asyncio.run(_flow_toggle())
