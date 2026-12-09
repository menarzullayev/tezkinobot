"""SEC12 — browser Login Widget session (tz_web) is a trusted ticket viewer source."""

import asyncio
import functools

from starlette.requests import Request
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.presentation.api.public_stream as ps
from app.modules.identity_auth.infrastructure import auth_session as auth_session_mod  # noqa: F401 — register AuthSession on Base
from app.modules.identity_auth.infrastructure.tokens import WEB_SESSION_COOKIE, create_web_session_token
from app.modules.identity_auth.infrastructure.auth_session import AuthSession
from app.infrastructure.database import Base
from app.modules.access_entitlement.domain.entitlement import AccessPolicy
from app.modules.access_entitlement.application.entitlement import FreePublicGate
from app.modules.access_entitlement.application.entitlement import ChannelMembershipGate, EntitlementService
from app.infrastructure.models import PublicTitle, User
from app.presentation.api.deps.viewer_resolve import resolve_verified_telegram_id

SECRET = "test-secret"  # noqa: S105
UID = 777001


def _dummy_request(cookies: dict[str, str] | None = None, headers: dict[str, str] | None = None) -> Request:
    """A real request: cookies and headers are parsed by starlette, as in production."""
    raw = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    if cookies:
        raw.append((b"cookie", "; ".join(f"{k}={v}" for k, v in cookies.items()).encode()))
    return Request({"type": "http", "method": "GET", "path": "/", "headers": raw, "query_string": b""})


async def _new_db():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def _configure(monkeypatch: pytest.MonkeyPatch, member: bool = True) -> None:
    monkeypatch.setattr(ps.settings, "stream_signing_secret", SECRET)
    monkeypatch.setattr(ps.settings, "public_stream_base_url", "https://stream.test")
    monkeypatch.setattr(ps.settings, "telegram_bot_token", "123456:TEST")
    monkeypatch.setattr(ps.settings, "ticket_ttl_sec", 900)
    monkeypatch.setattr(ps.settings, "bound_ticket_ttl_max_sec", 3600)
    monkeypatch.setattr(ps.settings, "entitlement_channel_id", -100999)
    monkeypatch.setattr(ps.settings, "jwt_secret", "test-jwt-secret-for-sec12")

    async def _check(channel_id: int, telegram_id: int) -> bool:
        return member

    monkeypatch.setattr(
        ps,
        "entitlement_service",
        EntitlementService(
            gates={
                AccessPolicy.FREE_PUBLIC: FreePublicGate(),
                AccessPolicy.CHANNEL_GATED: ChannelMembershipGate(channel_id=-100999, is_member=_check),
            }
        ),
    )


def _sync(fn):
    """Run an async test body to completion: this suite has no pytest-asyncio (CI installs requirements + pytest only)."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        return asyncio.run(fn(*args, **kwargs))

    return wrapper


@_sync
async def test_resolve_viewer_from_tz_web_cookie(monkeypatch):
    monkeypatch.setattr("app.presentation.api.deps.viewer_resolve.settings.jwt_secret", "test-jwt-secret-for-sec12")
    monkeypatch.setattr(
        "app.modules.identity_auth.infrastructure.tokens.settings.jwt_secret", "test-jwt-secret-for-sec12"
    )
    engine, Session = await _new_db()
    async with Session() as db:
        db.add(User(telegram_id=UID, username="u"))
        db.add(AuthSession(telegram_id=UID, auth_version=0))
        await db.commit()
        token = create_web_session_token(UID, version=0)
        req = _dummy_request(cookies={WEB_SESSION_COOKIE: token})
        tid = await resolve_verified_telegram_id(req, None, db)
        assert tid == UID
    await engine.dispose()


@_sync
async def test_ticket_accepts_tz_web_for_channel_gated(monkeypatch):
    _configure(monkeypatch, member=True)
    monkeypatch.setattr("app.presentation.api.deps.viewer_resolve.settings.jwt_secret", "test-jwt-secret-for-sec12")
    monkeypatch.setattr(
        "app.modules.identity_auth.infrastructure.tokens.settings.jwt_secret", "test-jwt-secret-for-sec12"
    )
    engine, Session = await _new_db()
    async with Session() as db:
        db.add(
            PublicTitle(
                tezkino_id="gated-web",
                title="Gated",
                access_policy=AccessPolicy.CHANNEL_GATED.value,
                source_type="telegram",
                channel_message_id=1,
                is_active=True,
            )
        )
        db.add(User(telegram_id=UID, username="u"))
        db.add(AuthSession(telegram_id=UID, auth_version=0))
        await db.commit()
        token = create_web_session_token(UID, version=0)
        req = _dummy_request(cookies={WEB_SESSION_COOKIE: token})
        res = await ps.create_ticket(ps.TicketRequest(id="gated-web"), req, db)
        assert "playUrl" in res
        assert f"tid={UID}" in res["playUrl"]
    await engine.dispose()


@_sync
async def test_revoked_tz_web_is_anonymous(monkeypatch):
    monkeypatch.setattr("app.presentation.api.deps.viewer_resolve.settings.jwt_secret", "test-jwt-secret-for-sec12")
    monkeypatch.setattr(
        "app.modules.identity_auth.infrastructure.tokens.settings.jwt_secret", "test-jwt-secret-for-sec12"
    )
    engine, Session = await _new_db()
    async with Session() as db:
        db.add(User(telegram_id=UID, username="u"))
        db.add(AuthSession(telegram_id=UID, auth_version=2))
        await db.commit()
        token = create_web_session_token(UID, version=0)  # stale ver
        req = _dummy_request(cookies={WEB_SESSION_COOKIE: token})
        assert await resolve_verified_telegram_id(req, None, db) is None
    await engine.dispose()
