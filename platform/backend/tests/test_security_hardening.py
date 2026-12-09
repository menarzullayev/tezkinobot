"""Security hardening regressions: SEC1 (prod JWT-secret guard) + SEC2 (missing-`ver` still revoked)."""

import asyncio

import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from starlette.requests import Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.presentation.api.deps.auth_deps import get_current_user
from app.modules.identity_auth.infrastructure.tokens import settings
from app.modules.identity_auth.infrastructure.auth_session import AuthSession, bump_auth_version  # noqa: F401 (registers table
from app.config import Settings
from app.infrastructure.database import Base
from app.infrastructure.models import User


# ---- SEC1: a production deploy must not boot with an empty/placeholder JWT secret ----
def _no_query_request() -> Request:
    """A real request without a query string: get_current_user reads it only for `?token=`."""
    return Request({"type": "http", "method": "GET", "path": "/", "headers": [], "query_string": b""})


def test_prod_rejects_placeholder_jwt_secret(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("JWT_SECRET", "change-me-in-production")
    with pytest.raises(ValueError):
        Settings(_env_file=None)


def test_prod_accepts_strong_secret(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("JWT_SECRET", "a-strong-random-secret")
    assert Settings(_env_file=None).environment == "production"


def test_dev_allows_default_secret(monkeypatch):
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    # default environment is development -> the placeholder secret is tolerated (no raise)
    assert Settings(_env_file=None).environment == "development"


# ---- SEC2: a token WITHOUT a `ver` claim must still be revoked by logout-all ----
def _bearer(token: str) -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


async def _no_ver_flow():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as db:
        db.add(User(id=1, telegram_id=123, username="u"))
        await db.commit()

        # a legacy-style token with NO `ver` claim
        no_ver = jwt.encode({"sub": "123", "type": "access"}, settings.jwt_secret, algorithm="HS256")

        # before any logout-all (auth_version 0): accepted
        user = await get_current_user(request=_no_query_request(), credentials=_bearer(no_ver), db=db)
        assert user.telegram_id == 123

        # after logout-all: missing `ver` is treated as 0 (fail-safe) -> rejected
        await bump_auth_version(db, 123)
        await db.commit()
        with pytest.raises(HTTPException) as ei:
            await get_current_user(request=_no_query_request(), credentials=_bearer(no_ver), db=db)
        assert ei.value.status_code == 401
    await engine.dispose()


def test_missing_ver_token_revoked_after_logout_all():
    asyncio.run(_no_ver_flow())
