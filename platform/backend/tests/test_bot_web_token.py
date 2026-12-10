"""Fix 1: bot-minted web/mini-app login tokens must carry the current auth_version.

Regression for the audit finding that `/web`, the Mini-App WebApp button, and `get_web_app_button`
minted tokens via `create_access_token(telegram_id)` WITHOUT a version claim, so `get_current_user`
treated them as `ver=0` and rejected them after any logout-all (SEC2). `mint_web_login_token` now
stamps the live version — the token authenticates now and is revoked by global logout, exactly like
the verify-code tokens. Mirrors the SEC2 test in test_security_hardening.py. In-memory SQLite.
"""

import asyncio

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from starlette.requests import Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.presentation.api.deps.auth_deps import get_current_user
from app.modules.identity_auth.infrastructure.auth_session import AuthSession, bump_auth_version  # noqa: F401 (registers table
from app.modules.identity_auth.infrastructure.web_login import mint_web_login_token
from app.infrastructure.database import Base
from app.infrastructure.models import User


def _no_query_request() -> Request:
    """A real request without a query string: get_current_user reads it only for `?token=`."""
    return Request({"type": "http", "method": "GET", "path": "/", "headers": [], "query_string": b""})


def _bearer(token: str) -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


async def _bot_token_flow():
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

        # a bot-minted web/mini-app token carries the CURRENT version and authenticates
        token = await mint_web_login_token(db, 123)
        user = await get_current_user(request=_no_query_request(), credentials=_bearer(token), db=db)
        assert user.telegram_id == 123

        # after a global logout that same token is stale (ver=0 < 1) -> rejected, like verify-code tokens
        await bump_auth_version(db, 123)
        await db.commit()
        with pytest.raises(HTTPException) as ei:
            await get_current_user(request=_no_query_request(), credentials=_bearer(token), db=db)
        assert ei.value.status_code == 401

        # a token minted AFTER the bump carries the new version and authenticates again
        token2 = await mint_web_login_token(db, 123)
        user2 = await get_current_user(request=_no_query_request(), credentials=_bearer(token2), db=db)
        assert user2.telegram_id == 123
    await engine.dispose()


def test_bot_web_token_carries_version_and_revoked_by_logout_all():
    asyncio.run(_bot_token_flow())
