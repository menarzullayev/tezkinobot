"""Sprint 1.9 #3 regression: auth_version -> auth/session domain, behavior IDENTICAL.

End-to-end через the real `get_current_user`: fresh token valid → global logout (bump) → old token
rejected (401 "invalidated") → new token valid. In-memory SQLite (StaticPool) — DB-siz/Postgres-siz.
"""

import asyncio

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from starlette.requests import Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.modules.identity_auth.infrastructure.tokens import create_access_token
from app.presentation.api.deps.auth_deps import get_current_user
from app.modules.identity_auth.infrastructure.auth_session import AuthSession, bump_auth_version, get_auth_version  # noqa: F401 (registers table
from app.infrastructure.database import Base
from app.infrastructure.models import User


def _no_query_request() -> Request:
    """A real request without a query string: get_current_user reads it only for `?token=`."""
    return Request({"type": "http", "method": "GET", "path": "/", "headers": [], "query_string": b""})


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


def _bearer(token: str) -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


async def _revocation_flow():
    engine, Session = _sessionmaker()
    await _create_all(engine)
    async with Session() as db:
        db.add(User(id=1, telegram_id=123, username="u"))
        await db.commit()

        v0 = await get_auth_version(db, 123)
        assert v0 == 0  # no session yet -> 0 (identical to old User.auth_version default)

        token = create_access_token(123, version=v0)
        user = await get_current_user(request=_no_query_request(), credentials=_bearer(token), db=db)
        assert user.telegram_id == 123  # fresh token accepted

        await bump_auth_version(db, 123)  # global logout
        await db.commit()
        assert await get_auth_version(db, 123) == 1

        # old token (ver=0) now rejected with the SAME 401 as before the refactor
        try:
            await get_current_user(request=_no_query_request(), credentials=_bearer(token), db=db)
            raise AssertionError("stale token must be rejected")
        except HTTPException as e:
            assert e.status_code == 401
            assert "invalidated" in e.detail.lower()

        # a freshly-issued token (ver=1) is accepted again
        new_token = create_access_token(123, version=await get_auth_version(db, 123))
        user2 = await get_current_user(request=_no_query_request(), credentials=_bearer(new_token), db=db)
        assert user2.telegram_id == 123
    await engine.dispose()


async def _domain_flow():
    engine, Session = _sessionmaker()
    await _create_all(engine)
    async with Session() as db:
        assert await get_auth_version(db, 999) == 0  # missing session -> 0
        assert await bump_auth_version(db, 999) == 1
        await db.commit()
        assert await get_auth_version(db, 999) == 1
    await engine.dispose()


def test_logout_all_revokes_old_tokens_identical_behavior():
    asyncio.run(_revocation_flow())


def test_auth_session_domain_get_and_bump():
    asyncio.run(_domain_flow())
