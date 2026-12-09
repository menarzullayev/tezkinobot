"""GET /v1/play source dispatch — ADR-013 hybrid serving (proxy 302 vs telegram MTProto Range).

The HMAC `verify_play` gate stays FIRST (access control, unchanged): a valid ticket is required before ANY
source is served. After the gate, `play_title` dispatches by `PublicTitle.source_type`:
  - proxy  → 302 RedirectResponse to `stream_url` (the ticket already gated access; the URL is a public source);
  - telegram → the existing MTProto Range stream (mocked here so the branch is exercised without live Telegram).

Route coroutines are called directly (the established platform test style). PublicTitle rows are inserted via the
ORM because the admin-register path only writes telegram-sourced rows.
"""

import asyncio
import time

from typing import Any, cast
from fastapi import HTTPException, Request
import pytest
from fastapi.responses import RedirectResponse, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.presentation.api.public_stream as ps
from app.infrastructure.database import Base
from app.modules.identity_auth.domain.hmac_sign import sign_play
from app.infrastructure.models import PublicTitle

SECRET = "test-secret"  # noqa: S105


# ----------------------------------------------------------------------------- helpers


class _DummyRequest:
    """Minimal Request stand-in — `play_title` only reads `request.headers.get('range')`."""

    headers: dict[str, str] = {}


async def _new_db() -> Any:
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def _valid_sig(title_id: str) -> tuple[str, str]:
    exp = str(int(time.time()) + 900)
    return exp, sign_play(SECRET, title_id, exp)


# ----------------------------------------------------------------------------- proxy source (302)


async def _proxy_flow() -> Any:
    engine, Session = await _new_db()
    async with Session() as db:
        url = "https://cdn.asilmedia.example/film.mp4"
        db.add(PublicTitle(tezkino_id="proxy-film", source_type="proxy", stream_url=url))
        db.add(PublicTitle(tezkino_id="proxy-nourl", source_type="proxy", stream_url=None))
        await db.commit()

        # VALID ticket → 302 redirect to the source URL (no backend bandwidth, gate already passed).
        exp, sig = _valid_sig("proxy-film")
        resp = await ps.play_title("proxy-film", cast(Request, _DummyRequest()), exp=exp, sig=sig, db=db)
        assert isinstance(resp, RedirectResponse)
        assert resp.status_code == 302
        assert resp.headers["location"] == url

        # INVALID sig → 403 (the gate holds; a bad ticket never reaches the source).
        with pytest.raises(HTTPException) as ei_bad:
            await ps.play_title("proxy-film", cast(Request, _DummyRequest()), exp=exp, sig="deadbeef", db=db)
        assert ei_bad.value.status_code == 403

        # MISSING sig → 403.
        with pytest.raises(HTTPException) as ei_none:
            await ps.play_title("proxy-film", cast(Request, _DummyRequest()), exp=exp, sig=None, db=db)
        assert ei_none.value.status_code == 403

        # proxy row with NULL stream_url → not a valid source → 404 (fail-closed), even with a valid ticket.
        exp2, sig2 = _valid_sig("proxy-nourl")
        with pytest.raises(HTTPException) as ei_404:
            await ps.play_title("proxy-nourl", cast(Request, _DummyRequest()), exp=exp2, sig=sig2, db=db)
        assert ei_404.value.status_code == 404
    await engine.dispose()


def test_play_proxy_source_dispatch(monkeypatch):
    monkeypatch.setattr(ps.settings, "stream_signing_secret", SECRET)
    asyncio.run(_proxy_flow())


# ----------------------------------------------------------------------------- telegram source (stays green)


class _FakeMedia:
    file_size = 2048


class _FakeMessage:
    document = _FakeMedia()
    video = None
    audio = None


class _FakeTG:
    is_connected = True


async def _telegram_flow() -> Any:
    engine, Session = await _new_db()
    async with Session() as db:
        # telegram source (default source_type) with a storage message + known size.
        db.add(PublicTitle(tezkino_id="tg-film", channel_message_id=42, file_size=2048))
        await db.commit()

        exp, sig = _valid_sig("tg-film")
        resp = await ps.play_title("tg-film", cast(Request, _DummyRequest()), exp=exp, sig=sig, db=db)
        assert isinstance(resp, StreamingResponse)
        assert resp.status_code == 200  # no Range header → full 200
    await engine.dispose()


def test_play_telegram_source_still_streams(monkeypatch):
    monkeypatch.setattr(ps.settings, "stream_signing_secret", SECRET)
    monkeypatch.setattr(ps, "tg_client", _FakeTG())

    async def _fake_get_message(message_id: int) -> Any:
        return _FakeMessage()

    async def _fake_stream(client, message, start, end):
        yield b"\x00" * (end - start + 1)

    monkeypatch.setattr(ps, "get_message_from_channel", _fake_get_message)
    monkeypatch.setattr(ps, "stream_file_generator", _fake_stream)
    asyncio.run(_telegram_flow())


# ----------------------------------------------------------------------------- suspended title (takedown)


async def _suspended_flow() -> Any:
    """ADR-013 Faza 2 takedown: a SUSPENDED title (is_active=False) stops SERVING — the serving-path lookup
    filters it, so both /v1/ticket (create_ticket) and /v1/play (play_title) 404, even with a valid ticket."""
    engine, Session = await _new_db()
    async with Session() as db:
        # an otherwise-streamable proxy title, but suspended by a copyright hide
        db.add(
            PublicTitle(
                tezkino_id="taken-down",
                source_type="proxy",
                stream_url="https://cdn.asilmedia.example/gone.mp4",
                is_active=False,
            )
        )
        await db.commit()

        # /v1/play with a VALID ticket → 404 (get_public_title filters the suspended row → not found).
        exp, sig = _valid_sig("taken-down")
        with pytest.raises(HTTPException) as ei_play:
            await ps.play_title("taken-down", cast(Request, _DummyRequest()), exp=exp, sig=sig, db=db)
        assert ei_play.value.status_code == 404

        # /v1/ticket for it → 404 as well (serving fully stopped, not just BROWSE).
        with pytest.raises(HTTPException) as ei_ticket:
            await ps.create_ticket(ps.TicketRequest(id="taken-down"), cast(Request, _DummyRequest()), db)
        assert ei_ticket.value.status_code == 404
    await engine.dispose()


def test_suspended_title_stops_serving(monkeypatch):
    monkeypatch.setattr(ps.settings, "stream_signing_secret", SECRET)
    asyncio.run(_suspended_flow())
