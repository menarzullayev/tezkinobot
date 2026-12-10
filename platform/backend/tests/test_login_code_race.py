"""SEC9 regression: a claimed login code must be consumed atomically — exactly one concurrent
verify can win, so a double-consume race can never mint two token sets for the same code.

In-memory SQLite over a single connection (StaticPool) serializes writes, so a true `asyncio.gather`
of two verifies can't interleave at the DB level. We therefore reproduce the race deterministically:
- end-to-end, a SECOND verify of an already-consumed code returns the normal used/invalid error and
  mints NO second token set (test_double_consume_yields_no_second_token);
- at the statement level, running the exact atomic-claim DELETE twice returns rowcount 1 then 0, which
  is the guard the loser branch relies on (test_atomic_claim_second_consume_rowcount_zero).

Happy-path, expired, wrong-code and not-yet-verified behaviors are asserted unchanged.
"""

import asyncio
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.modules.identity_auth.infrastructure.tokens import verify_token_payload
from app.modules.identity_auth.infrastructure.auth_session import AuthSession  # noqa: F401 (registers auth_sessions table for get_auth_version
from app.infrastructure.database import Base
from app.infrastructure.models import LoginCode, User
from app.presentation.api.auth import limiter, verify_login_code
from app.modules.identity_auth.presentation.schemas import VerifyCodeRequest
from app.shared.time_utils import utcnow

CODE = "ABCD1234"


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


async def _seed(db, *, code=CODE, telegram_id=123, expires_in=timedelta(minutes=5)):
    """Insert a user (unless telegram_id is None) and a login code with the given claim/expiry state."""
    if telegram_id is not None:
        db.add(User(id=1, telegram_id=telegram_id, username="u"))
    db.add(LoginCode(code=code, telegram_id=telegram_id, expires_at=utcnow() + expires_in))
    await db.commit()


async def _verify(db, code=CODE):
    """Call the real endpoint with the limiter disabled (request state is unused when disabled)."""
    return await verify_login_code(request=None, code_request=VerifyCodeRequest(code=code), db=db)


# ---------------------------------------------------------------------------
# SEC9: double-consume must not mint a second token set
# ---------------------------------------------------------------------------
async def _double_consume_flow():
    engine, Session = _sessionmaker()
    await _create_all(engine)
    async with Session() as db:
        await _seed(db, telegram_id=123)

        # First verify wins: mints a valid token set and consumes the code.
        first = await _verify(db)
        assert first.access_token and first.refresh_token
        payload = verify_token_payload(first.access_token, token_type="access")  # noqa: S106
        assert payload is not None
        assert payload["sub"] == "123"
        # code is gone after a successful consume
        assert (await db.execute(select(LoginCode).where(LoginCode.code == CODE))).scalar_one_or_none() is None

        # Second verify of the same code loses: same used/invalid-code error, NO second token set.
        with pytest.raises(HTTPException) as ei:
            await _verify(db)
        assert ei.value.status_code == 400
        assert ei.value.detail == "Invalid login code"
    await engine.dispose()


def test_double_consume_yields_no_second_token():
    limiter.enabled = False
    try:
        asyncio.run(_double_consume_flow())
    finally:
        limiter.enabled = True


# ---------------------------------------------------------------------------
# SEC9: the atomic-claim statement is the race guard — second consume => rowcount 0
# ---------------------------------------------------------------------------
async def _atomic_claim_flow():
    engine, Session = _sessionmaker()
    await _create_all(engine)
    async with Session() as db:
        await _seed(db, telegram_id=123)

        now = utcnow()
        stmt = delete(LoginCode).where(
            LoginCode.code == CODE,
            LoginCode.telegram_id.is_not(None),
            LoginCode.expires_at >= now,
        )

        # Winner: the row is present -> exactly one row affected.
        won = await db.execute(stmt)
        await db.commit()
        assert won.rowcount == 1

        # Loser (stale second consume of the same code): the row is already gone -> zero rows affected,
        # which is precisely what routes the racing verify into the "Invalid login code" branch.
        lost = await db.execute(stmt)
        await db.commit()
        assert lost.rowcount == 0
    await engine.dispose()


def test_atomic_claim_second_consume_rowcount_zero():
    asyncio.run(_atomic_claim_flow())


# ---------------------------------------------------------------------------
# Unchanged behavior: happy path, expired, wrong code, not-yet-verified
# ---------------------------------------------------------------------------
async def _happy_flow():
    engine, Session = _sessionmaker()
    await _create_all(engine)
    async with Session() as db:
        await _seed(db, telegram_id=123)
        resp = await _verify(db)
        assert resp.user.telegram_id == 123
        assert resp.access_token and resp.refresh_token
    await engine.dispose()


def test_happy_path_mints_tokens_and_consumes_code():
    limiter.enabled = False
    try:
        asyncio.run(_happy_flow())
    finally:
        limiter.enabled = True


async def _expired_flow():
    engine, Session = _sessionmaker()
    await _create_all(engine)
    async with Session() as db:
        await _seed(db, telegram_id=123, expires_in=timedelta(minutes=-1))
        with pytest.raises(HTTPException) as ei:
            await _verify(db)
        assert ei.value.status_code == 400
        assert ei.value.detail == "Login code expired"
        # expired code is cleaned up
        assert (await db.execute(select(LoginCode).where(LoginCode.code == CODE))).scalar_one_or_none() is None
    await engine.dispose()


def test_expired_code_rejected_and_deleted():
    limiter.enabled = False
    try:
        asyncio.run(_expired_flow())
    finally:
        limiter.enabled = True


async def _wrong_code_flow():
    engine, Session = _sessionmaker()
    await _create_all(engine)
    async with Session() as db:
        await _seed(db, telegram_id=123)
        with pytest.raises(HTTPException) as ei:
            await _verify(db, code="ZZZZ9999")
        assert ei.value.status_code == 400
        assert ei.value.detail == "Invalid login code"
    await engine.dispose()


def test_wrong_code_rejected():
    limiter.enabled = False
    try:
        asyncio.run(_wrong_code_flow())
    finally:
        limiter.enabled = True


async def _not_yet_verified_flow():
    engine, Session = _sessionmaker()
    await _create_all(engine)
    async with Session() as db:
        # unclaimed code (telegram_id NULL) — the TV is still polling; it must survive.
        await _seed(db, telegram_id=None)
        with pytest.raises(HTTPException) as ei:
            await _verify(db)
        assert ei.value.status_code == 400
        assert ei.value.detail == "Code not yet verified"
        # polling semantics preserved: an unclaimed code is NOT deleted
        assert (await db.execute(select(LoginCode).where(LoginCode.code == CODE))).scalar_one_or_none() is not None
    await engine.dispose()


def test_unclaimed_code_survives_polling():
    limiter.enabled = False
    try:
        asyncio.run(_not_yet_verified_flow())
    finally:
        limiter.enabled = True
