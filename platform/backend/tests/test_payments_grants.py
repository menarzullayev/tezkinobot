"""Payment ledger + entitlement grants (ADR-018 build steps 2-3).

Covers the Transaction/EntitlementGrant models, the DB-level idempotency keys, `apply_paid_transaction`
(idempotent, webhook-only grant write) and `has_active_grant` (the live gate read). Credential-free — no live
payments; grants are minted from synthetic Transactions. The alembic round-trip + no-drift for the new tables is
covered by `test_migration_roundtrip.py` (runs the whole chain incl. 0011 on SQLite; Postgres in CI).

Idempotency note (see agent-memory `aiosqlite-integrityerror-greenlet`): the CONCURRENT SAVEPOINT-recovery branch
of apply_paid_transaction cannot be driven deterministically under aiosqlite (a mid-flight IntegrityError corrupts
SQLAlchemy's greenlet context). We instead pin the two invariants it rests on, LINEARLY: (a) the unique key
actually raises IntegrityError on a duplicate grant, and (b) a sequential replay converges to exactly one grant.
"""

import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.infrastructure.database as database_mod
from app.infrastructure.database import Base
from app.modules.access_entitlement.infrastructure.grant_reader import _default_grant_reader, _numeric_content_ref
from app.modules.access_entitlement.infrastructure.entitlement_grants import (
    SCOPE_FILM,
    SCOPE_PREMIUM,
    apply_paid_transaction,
    has_active_grant,
)
from app.infrastructure.models import EntitlementGrant, Transaction
from app.shared.time_utils import utcnow

# ----------------------------------------------------------------------------- harness


async def _new_db():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _persist_tx(
    db: AsyncSession,
    *,
    user_ref: int,
    scope: str,
    provider_ref: str,
    content_id: int | None = None,
    provider: str = "stars",
    amount_minor: int = 500,
    currency: str = "XTR",
    status: str = "paid",
) -> Transaction:
    tx = Transaction(
        user_ref=user_ref,
        provider=provider,
        provider_ref=provider_ref,
        amount_minor=amount_minor,
        currency=currency,
        content_id=content_id,
        scope=scope,
        status=status,
    )
    db.add(tx)
    await db.commit()
    await db.refresh(tx)
    return tx


async def _grant_count(db: AsyncSession) -> int:
    return (await db.execute(select(func.count()).select_from(EntitlementGrant))).scalar_one()


# ----------------------------------------------------------------------------- models + schema


def test_models_persist_and_read():
    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            tx = await _persist_tx(db, user_ref=100, scope=SCOPE_FILM, content_id=42, provider_ref="pay-1")
            assert tx.id is not None
            assert tx.status == "paid"
            grant = EntitlementGrant(
                user_ref=100, scope=SCOPE_FILM, content_id=42, source_transaction_id=tx.id, expires_at=None
            )
            db.add(grant)
            await db.commit()
            row = (await db.execute(select(EntitlementGrant).where(EntitlementGrant.id == grant.id))).scalar_one()
            assert row.source_transaction_id == tx.id
            assert row.expires_at is None  # perpetual
            assert row.created_at is not None  # ORM-side default applied
        await engine.dispose()

    asyncio.run(_flow())


def test_transaction_unique_provider_ref_is_idempotency_key():
    """UNIQUE(provider, provider_ref) — a webhook replay of the same provider payment cannot insert twice."""

    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            await _persist_tx(db, user_ref=1, scope=SCOPE_PREMIUM, provider_ref="dup", provider="stars")
            dup = Transaction(
                user_ref=1, provider="stars", provider_ref="dup", amount_minor=1, currency="XTR", scope=SCOPE_PREMIUM
            )
            db.add(dup)
            with pytest.raises(IntegrityError):
                await db.flush()
            await db.rollback()
            # A DIFFERENT provider with the same ref is fine (the key is the pair).
            other = await _persist_tx(db, user_ref=1, scope=SCOPE_PREMIUM, provider_ref="dup", provider="payme")
            assert other.id is not None
        await engine.dispose()

    asyncio.run(_flow())


def test_grant_unique_source_transaction_is_idempotency_key():
    """UNIQUE(source_transaction_id) — one grant per transaction. This is the DB guarantee apply_paid_transaction's
    INSERT-if-absent rests on (a concurrent replay's second insert trips it, per the agent-memory note)."""

    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            tx = await _persist_tx(db, user_ref=7, scope=SCOPE_FILM, content_id=9, provider_ref="one")
            db.add(EntitlementGrant(user_ref=7, scope=SCOPE_FILM, content_id=9, source_transaction_id=tx.id))
            await db.commit()
            db.add(EntitlementGrant(user_ref=7, scope=SCOPE_FILM, content_id=9, source_transaction_id=tx.id))
            with pytest.raises(IntegrityError):
                await db.flush()
            await db.rollback()
        await engine.dispose()

    asyncio.run(_flow())


# ----------------------------------------------------------------------------- apply_paid_transaction


def test_apply_paid_transaction_film_is_perpetual():
    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            tx = await _persist_tx(db, user_ref=200, scope=SCOPE_FILM, content_id=555, provider_ref="ppv-1")
            grant = await apply_paid_transaction(db, tx)
            assert grant.scope == SCOPE_FILM
            assert grant.content_id == 555  # bound to the purchased film
            assert grant.expires_at is None  # PPV = perpetual
            assert grant.source_transaction_id == tx.id
        await engine.dispose()

    asyncio.run(_flow())


def test_apply_paid_transaction_premium_dated_from_duration_and_expires_at():
    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            tx = await _persist_tx(db, user_ref=201, scope=SCOPE_PREMIUM, provider_ref="prem-1")
            before = utcnow()
            grant = await apply_paid_transaction(db, tx, duration=timedelta(days=30))
            assert grant.scope == SCOPE_PREMIUM
            assert grant.content_id is None  # premium is broad, content-agnostic
            assert grant.expires_at is not None
            assert grant.expires_at > before  # a dated future window

            tx2 = await _persist_tx(db, user_ref=202, scope=SCOPE_PREMIUM, provider_ref="prem-2")
            fixed = utcnow() + timedelta(days=7)
            grant2 = await apply_paid_transaction(db, tx2, expires_at=fixed)
            assert grant2.expires_at is not None
            assert abs((grant2.expires_at - fixed).total_seconds()) < 1  # explicit expiry honored
        await engine.dispose()

    asyncio.run(_flow())


def test_apply_paid_transaction_premium_requires_expiry():
    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            tx = await _persist_tx(db, user_ref=203, scope=SCOPE_PREMIUM, provider_ref="prem-3")
            with pytest.raises(ValueError):
                await apply_paid_transaction(db, tx)  # premium with neither duration nor expires_at
        await engine.dispose()

    asyncio.run(_flow())


def test_apply_paid_transaction_idempotent_replay_returns_same_grant():
    """A replay of the SAME transaction returns the existing grant — never a second grant, never a stacked
    expiry. Sequential (fast-path) reproduction; deterministic under aiosqlite."""

    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            tx = await _persist_tx(db, user_ref=300, scope=SCOPE_FILM, content_id=77, provider_ref="replay")
            g1 = await apply_paid_transaction(db, tx)
            g2 = await apply_paid_transaction(db, tx)  # webhook replay
            assert g1.id == g2.id  # same grant object
            assert await _grant_count(db) == 1  # exactly one grant row
        await engine.dispose()

    asyncio.run(_flow())


# ----------------------------------------------------------------------------- has_active_grant


def test_has_active_grant_ppv_allows_only_that_film():
    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            tx = await _persist_tx(db, user_ref=400, scope=SCOPE_FILM, content_id=42, provider_ref="f-42")
            await apply_paid_transaction(db, tx)  # perpetual grant for film 42
            assert await has_active_grant(db, 400, SCOPE_FILM, 42) is True  # that film
            assert await has_active_grant(db, 400, SCOPE_FILM, 43) is False  # a different film
            assert await has_active_grant(db, 999, SCOPE_FILM, 42) is False  # a different viewer
            assert await has_active_grant(db, 400, SCOPE_PREMIUM) is False  # a PPV grant is not premium
        await engine.dispose()

    asyncio.run(_flow())


def test_has_active_grant_film_scope_requires_content_id():
    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            tx = await _persist_tx(db, user_ref=401, scope=SCOPE_FILM, content_id=42, provider_ref="f-42b")
            await apply_paid_transaction(db, tx)
            # A film read with no numeric content id can't identify the film → fail-closed False (no broad match).
            assert await has_active_grant(db, 401, SCOPE_FILM, None) is False
        await engine.dispose()

    asyncio.run(_flow())


def test_has_active_grant_premium_broad_and_expiry():
    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            # Non-expired premium → allows broadly (content-agnostic).
            live = await _persist_tx(db, user_ref=500, scope=SCOPE_PREMIUM, provider_ref="live")
            await apply_paid_transaction(db, live, duration=timedelta(days=1))
            assert await has_active_grant(db, 500, SCOPE_PREMIUM) is True
            assert await has_active_grant(db, 500, SCOPE_PREMIUM, 12345) is True  # any content while premium

            # Expired premium → denies.
            exp = await _persist_tx(db, user_ref=501, scope=SCOPE_PREMIUM, provider_ref="expired")
            await apply_paid_transaction(db, exp, expires_at=utcnow() - timedelta(seconds=1))
            assert await has_active_grant(db, 501, SCOPE_PREMIUM) is False

            # No grant at all → denies.
            assert await has_active_grant(db, 502, SCOPE_PREMIUM) is False
            assert await has_active_grant(db, 502, SCOPE_FILM, 1) is False
        await engine.dispose()

    asyncio.run(_flow())


# ----------------------------------------------------------------------------- production reader wiring


def test_numeric_content_ref_coerces_only_decimals():
    assert _numeric_content_ref("42") == 42
    assert _numeric_content_ref("merlin-65") is None
    assert _numeric_content_ref("") is None


def test_default_grant_reader_reads_live_grant():
    """The production reader opens its OWN platform session (patched to a test engine) and does the live read —
    proving the wired read path + the str tezkino_id → numeric coercion."""

    async def _flow():
        engine, Session = await _new_db()
        original = database_mod.async_session
        database_mod.async_session = (
            Session  # the reader lazy-imports app.infrastructure.database.async_session at call time
        )
        try:
            async with Session() as db:
                tx = await _persist_tx(db, user_ref=600, scope=SCOPE_FILM, content_id=42, provider_ref="live-42")
                await apply_paid_transaction(db, tx)
            assert await _default_grant_reader(600, SCOPE_FILM, "42") is True  # that film
            assert await _default_grant_reader(600, SCOPE_FILM, "999") is False  # a different film
            assert await _default_grant_reader(999, SCOPE_FILM, "42") is False  # a different viewer
            assert await _default_grant_reader(600, SCOPE_FILM, "merlin-65") is False  # unresolvable id → deny
            assert await _default_grant_reader(600, SCOPE_PREMIUM, "42") is False  # no premium grant
        finally:
            database_mod.async_session = original
            await engine.dispose()

    asyncio.run(_flow())
