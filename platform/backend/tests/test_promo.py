"""PromoCode domeni — service + attribution testlari (ADR-010 §18.1).

In-memory SQLite (StaticPool, bitta ulanish), service coroutine'larini to'g'ridan chaqiradi. Qamrov: redeem
happy-path + expired/exhausted/inactive/not-found, idempotent double-redeem (bir user ikki marta → bitta
redemption, count o'zgarmaydi), attribution yozuvi (source/campaign/content_id), lookup validlik holatlari,
create uniqueligi va kod normalizatsiyasi (case-insensitive). Migratsiya round-trip'i `test_migration_roundtrip`
(head endi 0003'ni qamraydi) + DoD'dagi qo'lda alembic yugurishi bilan tekshiriladi.
"""

import asyncio
from datetime import UTC, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.modules.access_entitlement.infrastructure.promo as promo_mod
from app.infrastructure.database import Base
from app.modules.access_entitlement.domain.promo import DuplicatePromoCodeError, PromoStatus
from app.modules.access_entitlement.infrastructure.promo import PromoRedemption, create_promo_code, lookup, redeem
from app.shared.time_utils import as_naive_utc, utcnow


class _fast_path_misses_once:
    """Force ``redeem``'s idempotency fast-path SELECT to miss exactly once, then behave normally.

    Single-connection StaticPool serializes writes, so a true concurrent race can't be reproduced here. But the
    interesting branches (exhaustion-boundary re-check, IntegrityError rollback) only fire when the fast-path
    ``_find_redemption`` misses a redemption that actually exists — i.e. a stale snapshot under a real race. This
    patches ``_find_redemption`` to return None on its first call (the stale fast-path SELECT) and delegate to
    the real implementation afterwards (so the branch's own re-check sees the true row), deterministically.
    """

    def __enter__(self):
        self._real = promo_mod._find_redemption
        self._calls = 0

        async def _flaky(db, promo_code_id, user_ref):
            self._calls += 1
            if self._calls == 1:
                return None
            return await self._real(db, promo_code_id, user_ref)

        promo_mod._find_redemption = _flaky
        return self

    def __exit__(self, *exc):
        promo_mod._find_redemption = self._real
        return False


async def _new_db():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _uses_count(db: AsyncSession, code_id: int) -> int:
    from app.modules.access_entitlement.infrastructure.promo import PromoCode

    return (await db.execute(select(PromoCode.uses_count).where(PromoCode.id == code_id))).scalar_one()


async def _redemption_count(db: AsyncSession, code_id: int) -> int:
    return (
        await db.execute(
            select(func.count()).select_from(PromoRedemption).where(PromoRedemption.promo_code_id == code_id)
        )
    ).scalar_one()


# ----------------------------------------------------------------------------- redeem flows


async def _flow_happy_and_attribution():
    engine, Session = await _new_db()
    async with Session() as db:
        promo = await create_promo_code(db, code="38124", content_id=38124, campaign="reel_38124", source="instagram")
        assert promo.code == "38124" and promo.uses_count == 0

        result = await redeem(db, "38124", user_ref=555)
        assert result.status is PromoStatus.REDEEMED and result.ok
        assert await _uses_count(db, promo.id) == 1
        assert await _redemption_count(db, promo.id) == 1

        # attribution: redemption ties user → code, defaults content_id to the code's routing target
        red = result.redemption
        assert red is not None
        assert red.user_ref == 555
        assert red.content_id == 38124
        assert red.promo_code.source == "instagram"
        assert red.promo_code.campaign == "reel_38124"
    await engine.dispose()


async def _flow_idempotent_double_redeem():
    engine, Session = await _new_db()
    async with Session() as db:
        promo = await create_promo_code(db, code="SUMMER", content_id=None)

        first = await redeem(db, "SUMMER", user_ref=777)
        assert first.status is PromoStatus.REDEEMED
        assert await _uses_count(db, promo.id) == 1

        # same user again → idempotent success, NO double count, still one redemption row
        second = await redeem(db, "SUMMER", user_ref=777)
        assert second.status is PromoStatus.ALREADY_REDEEMED and second.ok
        assert await _uses_count(db, promo.id) == 1
        assert await _redemption_count(db, promo.id) == 1
    await engine.dispose()


async def _flow_exhausted():
    engine, Session = await _new_db()
    async with Session() as db:
        promo = await create_promo_code(db, code="LIMITED", max_uses=1)

        r1 = await redeem(db, "LIMITED", user_ref=1)
        assert r1.status is PromoStatus.REDEEMED
        # a DIFFERENT user hits the cap
        r2 = await redeem(db, "LIMITED", user_ref=2)
        assert r2.status is PromoStatus.EXHAUSTED and not r2.ok
        assert await _uses_count(db, promo.id) == 1
        assert await _redemption_count(db, promo.id) == 1
    await engine.dispose()


async def _flow_expired():
    engine, Session = await _new_db()
    async with Session() as db:
        promo = await create_promo_code(db, code="OLD", expires_at=utcnow() - timedelta(hours=1))
        result = await redeem(db, "OLD", user_ref=9)
        assert result.status is PromoStatus.EXPIRED and not result.ok
        assert await _uses_count(db, promo.id) == 0
        assert await _redemption_count(db, promo.id) == 0
    await engine.dispose()


async def _flow_inactive():
    engine, Session = await _new_db()
    async with Session() as db:
        promo = await create_promo_code(db, code="DISABLED", is_active=False)
        result = await redeem(db, "DISABLED", user_ref=9)
        assert result.status is PromoStatus.INACTIVE and not result.ok
        assert await _redemption_count(db, promo.id) == 0
    await engine.dispose()


async def _flow_not_found():
    engine, Session = await _new_db()
    async with Session() as db:
        result = await redeem(db, "GHOST", user_ref=1)
        assert result.status is PromoStatus.NOT_FOUND and not result.ok
        assert result.promo_code is None
    await engine.dispose()


async def _flow_case_insensitive_normalization():
    engine, Session = await _new_db()
    async with Session() as db:
        promo = await create_promo_code(db, code="  summer38 ")
        assert promo.code == "SUMMER38"  # trimmed + uppercased on store
        # redeem with a differently-cased/padded spelling still resolves
        result = await redeem(db, "summer38", user_ref=42)
        assert result.status is PromoStatus.REDEEMED
        assert await _uses_count(db, promo.id) == 1
    await engine.dispose()


async def _flow_content_id_override():
    engine, Session = await _new_db()
    async with Session() as db:
        await create_promo_code(db, code="ROUTE", content_id=100)
        # explicit content_id at redeem time overrides the code default in the attribution row
        result = await redeem(db, "ROUTE", user_ref=5, content_id=200)
        assert result.status is PromoStatus.REDEEMED
        assert result.redemption is not None and result.redemption.content_id == 200
    await engine.dispose()


# ----------------------------------------------------------------------------- lookup


async def _flow_lookup():
    engine, Session = await _new_db()
    async with Session() as db:
        await create_promo_code(db, code="VALID1", content_id=321)
        await create_promo_code(db, code="EXP", expires_at=utcnow() - timedelta(minutes=1))
        await create_promo_code(db, code="OFF", is_active=False)
        await create_promo_code(db, code="FULL", max_uses=1)
        await redeem(db, "FULL", user_ref=1)  # exhaust it

        assert (await lookup(db, "valid1")).status is PromoStatus.VALID
        assert (await lookup(db, "valid1")).valid is True
        assert (await lookup(db, "valid1")).content_id == 321
        assert (await lookup(db, "EXP")).status is PromoStatus.EXPIRED
        assert (await lookup(db, "OFF")).status is PromoStatus.INACTIVE
        assert (await lookup(db, "FULL")).status is PromoStatus.EXHAUSTED
        assert (await lookup(db, "NOPE")).status is PromoStatus.NOT_FOUND
        # lookup never redeems: count untouched
        row = (await lookup(db, "valid1")).promo_code
        assert row is not None and row.uses_count == 0
    await engine.dispose()


# ----------------------------------------------------------------------------- create / constraints


async def _flow_duplicate_create():
    engine, Session = await _new_db()
    async with Session() as db:
        await create_promo_code(db, code="DUP")
        # same normalized code (different casing) → duplicate
        with pytest.raises(DuplicatePromoCodeError):
            await create_promo_code(db, code="dup")
    await engine.dispose()


async def _flow_redemption_unique_constraint():
    """DB-level guard that the idempotency uses relies on: (promo_code_id, user_ref) is unique."""
    engine, Session = await _new_db()
    async with Session() as db:
        promo = await create_promo_code(db, code="UNIQ")
        db.add(PromoRedemption(promo_code_id=promo.id, user_ref=1))
        db.add(PromoRedemption(promo_code_id=promo.id, user_ref=1))
        with pytest.raises(IntegrityError):
            await db.flush()
    await engine.dispose()


# --------------------------------------------------------------- concurrency-boundary regressions (review)


async def _flow_exhaustion_boundary_same_user_prior_redemption():
    """Review fix A: at the max_uses boundary, a same-user redeem whose fast-path SELECT missed (stale snapshot
    under a real race) must return idempotent ALREADY_REDEEMED, NOT a spurious EXHAUSTED — consistent with the
    sequential path. Pre-fix the rowcount==0 branch returned EXHAUSTED without re-checking the redemption."""
    engine, Session = await _new_db()
    async with Session() as db:
        promo = await create_promo_code(db, code="BOUNDARY", max_uses=1)
        first = await redeem(db, "BOUNDARY", user_ref=42)  # winner: uses_count 0->1, user 42 attributed
        assert first.status is PromoStatus.REDEEMED

        # user 42 redeems again, but the idempotency fast-path misses (as it would under contention); the code
        # is now exhausted so the atomic claim matches 0 rows and control hits the exhaustion branch.
        with _fast_path_misses_once():
            again = await redeem(db, "BOUNDARY", user_ref=42)
        assert again.status is PromoStatus.ALREADY_REDEEMED and again.ok  # not EXHAUSTED
        assert again.redemption is not None and again.redemption.user_ref == 42
        assert await _uses_count(db, promo.id) == 1  # no over-count
        assert await _redemption_count(db, promo.id) == 1
    await engine.dispose()


async def _flow_integrity_rollback_no_overcount():
    """Review findings #4/#6: the concurrent-duplicate INSERT path (unique violation) must roll back the
    uses_count increment (no over-count) and return ALREADY_REDEEMED. Force it by pre-seeding the redemption and
    making the fast-path miss, so redeem() claims a use, hits the unique constraint on flush, takes the except
    branch. Pre-fix a removed rollback would leave a phantom over-count that every sequential test still passed."""
    engine, Session = await _new_db()
    async with Session() as db:
        promo = await create_promo_code(db, code="RACE")  # unlimited max_uses
        db.add(PromoRedemption(promo_code_id=promo.id, user_ref=7))  # as if a racing txn committed it
        await db.commit()
        assert await _uses_count(db, promo.id) == 0  # the prior insert didn't touch the counter

        with _fast_path_misses_once():
            result = await redeem(db, "RACE", user_ref=7)
        assert result.status is PromoStatus.ALREADY_REDEEMED and result.ok
        assert result.redemption is not None
        assert await _uses_count(db, promo.id) == 0  # increment rolled back -> no over-count
        assert await _redemption_count(db, promo.id) == 1  # still just the one row
    await engine.dispose()


# --------------------------------------------------------------- expiry coverage regressions (review)


async def _flow_future_expiry_valid_and_redeemable():
    """Review finding #8: pin the 'not yet expired' direction — a non-null FUTURE expiry looks up VALID and
    redeems. Pre-fix only PAST expiries were tested, so dropping the date comparison would go unnoticed."""
    engine, Session = await _new_db()
    async with Session() as db:
        await create_promo_code(db, code="FUTURE", content_id=7, expires_at=utcnow() + timedelta(hours=1))
        assert (await lookup(db, "FUTURE")).status is PromoStatus.VALID
        result = await redeem(db, "FUTURE", user_ref=3)
        assert result.status is PromoStatus.REDEEMED and result.ok
    await engine.dispose()


async def _flow_tz_aware_expiry_converted_to_naive_utc():
    """Review fix B: a tz-aware expires_at is CONVERTED to UTC then stored naive. Using a +05:00 offset so a
    mere tzinfo-drop (the pre-fix SQLite behavior that hid the Postgres asyncpg crash) would store the wrong
    wall-clock (05:00) instead of the correct 00:00 UTC — this pins the conversion, not just the strip."""
    engine, Session = await _new_db()
    async with Session() as db:
        aware_plus5 = datetime(2030, 1, 1, 5, 0, tzinfo=timezone(timedelta(hours=5)))  # == 2030-01-01 00:00 UTC
        promo = await create_promo_code(db, code="TZ5", expires_at=aware_plus5)
        assert promo.expires_at == datetime(2030, 1, 1, 0, 0)  # converted to UTC, naive
        assert promo.expires_at.tzinfo is None
        result = await redeem(db, "TZ5", user_ref=1)  # far-future -> still redeemable
        assert result.status is PromoStatus.REDEEMED
    await engine.dispose()


def test_as_naive_utc_contract():
    """The create-boundary coercion: aware -> UTC-naive, naive -> unchanged, None -> None. Guards against a
    tz-aware expiry reaching a naive column (asyncpg TypeError on Postgres) independent of any dialect."""
    assert as_naive_utc(None) is None
    naive = datetime(2030, 1, 1, 12, 0)
    assert as_naive_utc(naive) is naive  # already naive -> assumed UTC, unchanged
    got = as_naive_utc(datetime(2030, 1, 1, 12, 0, tzinfo=UTC))
    assert got == naive and got.tzinfo is None
    assert as_naive_utc(datetime(2030, 1, 1, 17, 0, tzinfo=timezone(timedelta(hours=5)))) == naive  # converted


# ----------------------------------------------------------------------------- pytest entrypoints


def test_redeem_happy_path_and_attribution():
    asyncio.run(_flow_happy_and_attribution())


def test_redeem_idempotent_double_redeem():
    asyncio.run(_flow_idempotent_double_redeem())


def test_redeem_exhausted_max_uses():
    asyncio.run(_flow_exhausted())


def test_redeem_expired():
    asyncio.run(_flow_expired())


def test_redeem_inactive():
    asyncio.run(_flow_inactive())


def test_redeem_not_found():
    asyncio.run(_flow_not_found())


def test_code_normalization_case_insensitive():
    asyncio.run(_flow_case_insensitive_normalization())


def test_redeem_content_id_override():
    asyncio.run(_flow_content_id_override())


def test_lookup_validity_states():
    asyncio.run(_flow_lookup())


def test_duplicate_create_raises():
    asyncio.run(_flow_duplicate_create())


def test_redemption_unique_constraint():
    asyncio.run(_flow_redemption_unique_constraint())


def test_redeem_exhaustion_boundary_same_user_returns_already_redeemed():
    asyncio.run(_flow_exhaustion_boundary_same_user_prior_redemption())


def test_redeem_integrity_rollback_no_overcount():
    asyncio.run(_flow_integrity_rollback_no_overcount())


def test_future_expiry_is_valid_and_redeemable():
    asyncio.run(_flow_future_expiry_valid_and_redeemable())


def test_tz_aware_expiry_coerced_to_naive_utc():
    asyncio.run(_flow_tz_aware_expiry_converted_to_naive_utc())
