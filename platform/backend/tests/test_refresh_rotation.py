"""SEC6: refresh token rotation + reuse detection."""

import asyncio

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.modules.identity_auth.infrastructure.tokens import create_refresh_token, verify_token_payload
from app.modules.identity_auth.infrastructure.auth_session import AuthSession, bump_auth_version, get_auth_version  # noqa: F401
from app.infrastructure.database import Base
from app.infrastructure.models import User
from app.modules.identity_auth.infrastructure.refresh_session import RefreshSession, issue_refresh_token
from app.presentation.api.auth import refresh_token as refresh_endpoint
from app.modules.identity_auth.presentation.schemas import RefreshTokenRequest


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


async def _happy_rotate():
    engine, Session = _sessionmaker()
    await _create_all(engine)
    async with Session() as db:
        db.add(User(id=1, telegram_id=42, username="u"))
        await db.commit()
        v = await get_auth_version(db, 42)
        first = await issue_refresh_token(db, 42, version=v)
        await db.commit()

        resp = await refresh_endpoint(RefreshTokenRequest(refresh_token=first), db)
        assert resp.access_token and resp.refresh_token
        assert resp.refresh_token != first
        new_payload = verify_token_payload(resp.refresh_token, token_type="refresh")  # noqa: S106
        assert new_payload is not None
        assert new_payload["jti"]
        assert new_payload["fid"]

        # Old jti marked replaced
        old_payload = verify_token_payload(first, token_type="refresh")  # noqa: S106
        assert old_payload is not None
        old_jti = old_payload["jti"]
        row = (await db.execute(select(RefreshSession).where(RefreshSession.jti == old_jti))).scalar_one()
        assert row.replaced_by_jti == new_payload["jti"]
        assert row.revoked_at is not None
    await engine.dispose()


async def _reuse_detected():
    engine, Session = _sessionmaker()
    await _create_all(engine)
    async with Session() as db:
        db.add(User(id=1, telegram_id=42, username="u"))
        await db.commit()
        first = await issue_refresh_token(db, 42, version=0)
        await db.commit()

        second = await refresh_endpoint(RefreshTokenRequest(refresh_token=first), db)
        # Present the ORIGINAL again → reuse
        with pytest.raises(HTTPException) as ei:
            await refresh_endpoint(RefreshTokenRequest(refresh_token=first), db)
        assert ei.value.status_code == 401
        assert "reuse" in ei.value.detail.lower()

        # Family revoked; successor also dead
        with pytest.raises(HTTPException) as ei2:
            await refresh_endpoint(RefreshTokenRequest(refresh_token=second.refresh_token), db)
        assert ei2.value.status_code == 401

        # auth_version bumped
        assert await get_auth_version(db, 42) >= 1
    await engine.dispose()


async def _reject_pre_sec6_token():
    engine, Session = _sessionmaker()
    await _create_all(engine)
    async with Session() as db:
        db.add(User(id=1, telegram_id=7, username="u"))
        await db.commit()
        legacy = create_refresh_token(7, version=0)  # no jti/fid
        with pytest.raises(HTTPException) as ei:
            await refresh_endpoint(RefreshTokenRequest(refresh_token=legacy), db)
        assert ei.value.status_code == 401
    await engine.dispose()


async def _logout_all_kills_refresh():
    engine, Session = _sessionmaker()
    await _create_all(engine)
    async with Session() as db:
        db.add(User(id=1, telegram_id=9, username="u"))
        await db.commit()
        tok = await issue_refresh_token(db, 9, version=0)
        await db.commit()
        await bump_auth_version(db, 9)
        await db.commit()
        with pytest.raises(HTTPException):
            await refresh_endpoint(RefreshTokenRequest(refresh_token=tok), db)
    await engine.dispose()


def test_refresh_rotates():
    asyncio.run(_happy_rotate())


def test_refresh_reuse_detected():
    asyncio.run(_reuse_detected())


def test_refresh_rejects_legacy_without_jti():
    asyncio.run(_reject_pre_sec6_token())


def test_refresh_rejects_after_auth_version_bump():
    asyncio.run(_logout_all_kills_refresh())
