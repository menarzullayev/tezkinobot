"""§18.5 (b): ungated preview ticket mint + HMAC preview variant."""

import asyncio
import time
from urllib.parse import parse_qs, urlparse

from starlette.requests import Request
from typing import cast
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.presentation.api.public_stream as ps
from app.infrastructure.database import Base
from app.modules.identity_auth.domain.hmac_sign import sign_play, verify_play
from app.modules.access_entitlement.infrastructure.public_titles import upsert_public_title


def _dummy_request() -> Request:
    """A real request over https with no headers: create_ticket reads only the scheme and headers."""
    return Request(
        {
            "type": "http",
            "scheme": "https",
            "method": "POST",
            "path": "/",
            "headers": [],
            "query_string": b"",
            "server": ("test", 443),
        }
    )


async def _db():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def test_preview_hmac_variant_isolated():
    secret = "s"  # noqa: S105
    exp = str(int(time.time()) + 60)
    sig_pv = sign_play(secret, "as-1", exp, preview=True)
    sig_legacy = sign_play(secret, "as-1", exp)
    assert sig_pv != sig_legacy
    assert verify_play(secret, "as-1", exp, sig_pv, preview=True)
    assert not verify_play(secret, "as-1", exp, sig_pv)  # not legacy
    assert not verify_play(secret, "as-1", exp, sig_legacy, preview=True)


async def _preview_ticket_flow(monkeypatch):
    monkeypatch.setattr(ps.settings, "stream_signing_secret", "test-secret")
    monkeypatch.setattr(ps.settings, "public_stream_base_url", "https://play.test")
    monkeypatch.setattr(ps.settings, "preview_ticket_ttl_sec", 60)
    monkeypatch.setattr(ps.settings, "preview_max_seconds", 20)

    engine, Session = await _db()
    async with Session() as db:
        await upsert_public_title(
            db,
            {
                "tezkino_id": "as-preview",
                "title": "Preview Film",
                "channel_message_id": 1,
                "access_policy": "channel_gated",
            },
        )

        body = ps.TicketRequest(id="as-preview", preview=True)
        # no init data on this path, so create_ticket never reads core_db
        resp = await ps.create_ticket(
            body, _dummy_request(), db=db, core_db=cast(AsyncSession, None), x_telegram_init_data=None
        )
        assert resp["preview"] is True
        assert resp["previewSeconds"] == 20
        assert "preview=1" in resp["playUrl"]
        qs = parse_qs(urlparse(resp["playUrl"]).query)
        assert verify_play(
            "test-secret",
            "as-preview",
            qs["exp"][0],
            qs["sig"][0],
            preview=True,
        )
    await engine.dispose()


def test_preview_ticket_mints_without_viewer(monkeypatch):
    asyncio.run(_preview_ticket_flow(monkeypatch))


async def _paid_preview_denied(monkeypatch):
    monkeypatch.setattr(ps.settings, "stream_signing_secret", "test-secret")
    monkeypatch.setattr(ps.settings, "public_stream_base_url", "https://play.test")

    engine, Session = await _db()
    async with Session() as db:
        await upsert_public_title(
            db,
            {
                "tezkino_id": "as-paid",
                "title": "Paid",
                "channel_message_id": 1,
                "access_policy": "pay_per_film",
            },
        )
        body = ps.TicketRequest(id="as-paid", preview=True)
        try:
            await ps.create_ticket(
                body, _dummy_request(), db=db, core_db=cast(AsyncSession, None), x_telegram_init_data=None
            )
            raise AssertionError("paid preview must 403")
        except HTTPException as e:
            assert e.status_code == 403
    await engine.dispose()


def test_paid_title_refuses_preview(monkeypatch):
    asyncio.run(_paid_preview_denied(monkeypatch))
