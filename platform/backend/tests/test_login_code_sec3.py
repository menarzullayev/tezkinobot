"""SEC3: login-code IP bind + per-code lockout."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.modules.identity_auth.infrastructure.auth_session import AuthSession  # noqa: F401
from app.infrastructure.database import Base
from app.infrastructure.models import LoginCode, User
from app.modules.identity_auth.infrastructure.refresh_session import RefreshSession  # noqa: F401
from app.presentation.api import auth as auth_mod
from app.presentation.api.auth import limiter
from app.modules.identity_auth.presentation.schemas import VerifyCodeRequest
from app.shared.time_utils import utcnow

CODE = "SEC3CODE"


def _sessionmaker():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _create_all(engine):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def _request(ip: str) -> SimpleNamespace:
    return SimpleNamespace(
        client=SimpleNamespace(host=ip),
        headers={},
    )


async def _seed(db, *, request_ip="1.2.3.4", telegram_id=99):
    db.add(User(id=1, telegram_id=telegram_id, username="u"))
    db.add(
        LoginCode(
            code=CODE,
            telegram_id=telegram_id,
            expires_at=utcnow() + timedelta(minutes=5),
            request_ip=request_ip,
            failed_attempts=0,
        )
    )
    await db.commit()


async def _wrong_ip_lockout(monkeypatch):
    monkeypatch.setattr(auth_mod.settings, "login_code_bind_ip", True)
    monkeypatch.setattr(auth_mod.settings, "login_code_max_failures", 3)
    monkeypatch.setattr(auth_mod.settings, "login_code_lockout_minutes", 15)

    engine, Session = _sessionmaker()
    await _create_all(engine)
    async with Session() as db:
        await _seed(db, request_ip="10.0.0.1")

        for _ in range(3):
            with pytest.raises(HTTPException) as ei:
                await auth_mod.verify_login_code(
                    request=_request("9.9.9.9"),
                    code_request=VerifyCodeRequest(code=CODE),
                    db=db,
                )
            assert ei.value.status_code in (400, 429)

        row = (await db.execute(select(LoginCode).where(LoginCode.code == CODE))).scalar_one()
        assert row.failed_attempts >= 3
        assert row.locked_until is not None

        with pytest.raises(HTTPException) as ei2:
            await auth_mod.verify_login_code(
                request=_request("9.9.9.9"),
                code_request=VerifyCodeRequest(code=CODE),
                db=db,
            )
        assert ei2.value.status_code == 429
    await engine.dispose()


async def _same_ip_succeeds(monkeypatch):
    monkeypatch.setattr(auth_mod.settings, "login_code_bind_ip", True)

    engine, Session = _sessionmaker()
    await _create_all(engine)
    async with Session() as db:
        await _seed(db, request_ip="10.0.0.1")
        resp = await auth_mod.verify_login_code(
            request=_request("10.0.0.1"),
            code_request=VerifyCodeRequest(code=CODE),
            db=db,
        )
        assert resp.access_token and resp.refresh_token
        payload = __import__(
            "app.modules.identity_auth.infrastructure.tokens", fromlist=["verify_token_payload"]
        ).verify_token_payload(
            resp.refresh_token,
            token_type="refresh",  # noqa: S106
        )
        assert payload.get("jti")
    await engine.dispose()


def test_wrong_ip_lockout(monkeypatch):
    limiter.enabled = False
    try:
        asyncio.run(_wrong_ip_lockout(monkeypatch))
    finally:
        limiter.enabled = True


def test_matching_ip_consumes(monkeypatch):
    limiter.enabled = False
    try:
        asyncio.run(_same_ip_succeeds(monkeypatch))
    finally:
        limiter.enabled = True
