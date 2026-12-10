"""GET/PUT /api/me/appearance — per-viewer layout + skin (docs/design/2026-11-13-appearance-system.md).

Mounts ONLY the /api/me router on a throwaway FastAPI app over an in-memory SQLite platform DB and authenticates
with real HMAC-signed initData (the same path `require_viewer` uses in production), driven via httpx ASGI.
"""

import asyncio
import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.modules.identity_auth.domain.appearance import LAYOUTS, SKINS
from app.infrastructure.database import Base as PlatformBase
from app.infrastructure.database import get_db
from app.infrastructure.models import ViewerAppearance
from app.presentation.api import me as me_module

BOT_TOKEN = "123456:TEST-BOT-TOKEN-abcDEF"  # noqa: S105
ALICE, BOB = 777_001, 777_002
URL = "/api/me/appearance"


def _init_data(user_id: int) -> str:
    fields = {
        "auth_date": str(int(time.time())),
        "user": json.dumps({"id": user_id, "first_name": "T"}, separators=(",", ":")),
    }
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    return urlencode({**fields, "hash": hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()})


def _auth(user_id: int) -> dict[str, str]:
    return {"X-Telegram-Init-Data": _init_data(user_id)}


async def _setup(monkeypatch):
    monkeypatch.setattr(me_module.settings, "telegram_bot_token", BOT_TOKEN)
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(PlatformBase.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    app = FastAPI()
    app.include_router(me_module.router)

    async def _override_get_db():
        async with Session() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    return engine, Session, client


def _run(coro_fn, monkeypatch):
    async def main():
        engine, Session, client = await _setup(monkeypatch)
        try:
            async with client:
                await coro_fn(client, Session)
        finally:
            await engine.dispose()

    asyncio.run(main())


async def _rows(Session: async_sessionmaker[AsyncSession]) -> int:
    async with Session() as db:
        return int((await db.execute(select(func.count()).select_from(ViewerAppearance))).scalar_one())


def test_allowed_sets_match_contract():
    assert LAYOUTS == ("classic", "afisha", "kod", "arxiv")
    assert len(SKINS) == 13 and "native" in SKINS and len(set(SKINS)) == 13


def test_get_defaults_when_never_chosen(monkeypatch):
    async def flow(c, Session):
        r = await c.get(URL, headers=_auth(ALICE))
        assert r.status_code == 200, r.text
        assert r.json() == {"layout": "classic", "skin": "native", "stored": False}
        assert await _rows(Session) == 0  # a GET never creates a row

    _run(flow, monkeypatch)


def test_put_then_get_roundtrip(monkeypatch):
    async def flow(c, Session):
        r = await c.put(URL, json={"layout": "kod", "skin": "terminal"}, headers=_auth(ALICE))
        assert r.status_code == 200, r.text
        assert r.json() == {"layout": "kod", "skin": "terminal", "stored": True}
        g = await c.get(URL, headers=_auth(ALICE))
        assert g.json() == {"layout": "kod", "skin": "terminal", "stored": True}

    _run(flow, monkeypatch)


def test_every_allowed_value_is_accepted(monkeypatch):
    async def flow(c, Session):
        for layout in LAYOUTS:
            r = await c.put(URL, json={"layout": layout, "skin": "native"}, headers=_auth(ALICE))
            assert r.status_code == 200 and r.json()["layout"] == layout
        for skin in SKINS:
            r = await c.put(URL, json={"layout": "classic", "skin": skin}, headers=_auth(ALICE))
            assert r.status_code == 200 and r.json()["skin"] == skin

    _run(flow, monkeypatch)


def test_put_twice_upserts_single_row(monkeypatch):
    async def flow(c, Session):
        await c.put(URL, json={"layout": "afisha", "skin": "glass"}, headers=_auth(ALICE))
        r = await c.put(URL, json={"layout": "arxiv", "skin": "swiss"}, headers=_auth(ALICE))
        assert r.status_code == 200 and r.json() == {"layout": "arxiv", "skin": "swiss", "stored": True}
        assert await _rows(Session) == 1
        g = await c.get(URL, headers=_auth(ALICE))
        assert g.json() == {"layout": "arxiv", "skin": "swiss", "stored": True}

    _run(flow, monkeypatch)


@pytest.mark.parametrize(
    "body",
    [
        {"layout": "bogus", "skin": "native"},  # bad layout
        {"layout": "classic", "skin": "bogus"},  # bad skin
        {"layout": "Classic", "skin": "native"},  # case-sensitive
        {"layout": "classic", "skin": " native"},  # no trimming
        {"layout": "", "skin": "native"},
        {"layout": "classic", "skin": ""},
        {"layout": "classic"},  # missing skin
        {"skin": "native"},  # missing layout
        {},  # missing both
        {"layout": 1, "skin": "native"},  # wrong type
        {"layout": "classic", "skin": 5},
        {"layout": None, "skin": "native"},
        {"layout": ["classic"], "skin": "native"},
        {"layout": "classic", "skin": True},
        {"layout": "x" * 500, "skin": "native"},  # oversize
    ],
)
def test_put_invalid_body_is_422_and_stores_nothing(monkeypatch, body):
    async def flow(c, Session):
        r = await c.put(URL, json=body, headers=_auth(ALICE))
        assert r.status_code == 422, r.text
        assert await _rows(Session) == 0
        g = await c.get(URL, headers=_auth(ALICE))
        assert g.json()["stored"] is False

    _run(flow, monkeypatch)


def test_invalid_put_does_not_clobber_existing_choice(monkeypatch):
    async def flow(c, Session):
        await c.put(URL, json={"layout": "kod", "skin": "flat"}, headers=_auth(ALICE))
        r = await c.put(URL, json={"layout": "kod", "skin": "nope"}, headers=_auth(ALICE))
        assert r.status_code == 422
        g = await c.get(URL, headers=_auth(ALICE))
        assert g.json() == {"layout": "kod", "skin": "flat", "stored": True}

    _run(flow, monkeypatch)


def test_non_json_body_is_422(monkeypatch):
    async def flow(c, Session):
        r = await c.put(URL, content=b"not json", headers={**_auth(ALICE), "Content-Type": "application/json"})
        assert r.status_code == 422

    _run(flow, monkeypatch)


def test_extra_fields_are_ignored_like_neighbours(monkeypatch):
    async def flow(c, Session):
        r = await c.put(
            URL,
            json={"layout": "afisha", "skin": "clay", "telegram_id": BOB, "stored": False},
            headers=_auth(ALICE),
        )
        assert r.status_code == 200 and r.json() == {"layout": "afisha", "skin": "clay", "stored": True}
        # the body cannot redirect the write to another viewer
        g = await c.get(URL, headers=_auth(BOB))
        assert g.json()["stored"] is False

    _run(flow, monkeypatch)


def test_no_auth_is_401(monkeypatch):
    async def flow(c, Session):
        for call in (c.get(URL), c.put(URL, json={"layout": "classic", "skin": "native"})):
            r = await call
            assert r.status_code == 401, r.text
            assert r.json()["detail"] == {"error": "auth_required"}
        assert await _rows(Session) == 0

    _run(flow, monkeypatch)


def test_forged_init_data_is_401(monkeypatch):
    async def flow(c, Session):
        tampered = _init_data(ALICE).replace("hash=", "hash=0")  # corrupt the signature
        for hdr in ({"X-Telegram-Init-Data": tampered}, {"X-Telegram-Init-Data": "garbage"}):
            r = await c.put(URL, json={"layout": "kod", "skin": "flat"}, headers=hdr)
            assert r.status_code == 401
            assert (await c.get(URL, headers=hdr)).status_code == 401
        assert await _rows(Session) == 0

    _run(flow, monkeypatch)


def test_viewers_are_isolated(monkeypatch):
    async def flow(c, Session):
        await c.put(URL, json={"layout": "arxiv", "skin": "aurora"}, headers=_auth(ALICE))
        g = await c.get(URL, headers=_auth(BOB))
        assert g.json() == {"layout": "classic", "skin": "native", "stored": False}
        await c.put(URL, json={"layout": "kod", "skin": "terminal"}, headers=_auth(BOB))
        assert (await c.get(URL, headers=_auth(ALICE))).json() == {"layout": "arxiv", "skin": "aurora", "stored": True}
        assert await _rows(Session) == 2

    _run(flow, monkeypatch)
