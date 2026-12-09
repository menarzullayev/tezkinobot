"""Telegram Stars adapter logic (ADR-018 step 4) — credential-free, synthetic payloads, no live bot.

Covers the three Stars moments as pure core functions the aiogram handlers wrap:
  * ``start_star_purchase``   → a PENDING Transaction in the right content_id space + a price-free invoice payload
  * ``handle_pre_checkout``   → server-side known-order + payload-over-amount validation (never grants)
  * ``finalize_stars_payment``→ mark paid + grant, idempotent on the charge id (replay never double-grants)

The trust boundary (grant ONLY in finalize, never in pre_checkout, never off an unknown-order payload) is
asserted directly. Idempotency is pinned on the DETERMINISTIC sequential replay path (the concurrent
SAVEPOINT-recovery branch of finalize/apply_paid_transaction can't be driven under aiosqlite — see the SP2 note
in ``test_payments_grants.py`` — so we pin the invariants it rests on: the charge-id fast-path + one-tx/one-grant
convergence).
"""

import asyncio

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.infrastructure.database as database_mod
from app.infrastructure.database import Base
from app.modules.access_entitlement.infrastructure.grant_reader import _default_grant_reader
from app.modules.access_entitlement.infrastructure.entitlement_grants import SCOPE_FILM, SCOPE_PREMIUM, has_active_grant
from app.infrastructure.models import EntitlementGrant, Transaction
from app.presentation.bot import build_dispatcher
from app.presentation.bot.payments import (
    STARS_CURRENCY,
    STARS_PROVIDER,
    STARS_PROVIDER_TOKEN,
    StarsPaymentError,
    _grant_for_paid,
    decode_payload,
    encode_payload,
    finalize_stars_payment,
    handle_pre_checkout,
    start_star_purchase,
)

# ----------------------------------------------------------------------------- harness


async def _new_db():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _tx_count(db: AsyncSession) -> int:
    return (await db.execute(select(func.count()).select_from(Transaction))).scalar_one()


async def _grant_count(db: AsyncSession) -> int:
    return (await db.execute(select(func.count()).select_from(EntitlementGrant))).scalar_one()


# ----------------------------------------------------------------------------- payload envelope


def test_payload_carries_order_id_not_price():
    inv_order = "ord_xyz"
    payload = encode_payload(inv_order)
    assert decode_payload(payload) == inv_order  # round-trips
    assert decode_payload("someone-elses-payload") is None  # a foreign/malformed payload isn't ours
    assert decode_payload(None) is None
    assert decode_payload("") is None


# ----------------------------------------------------------------------------- 1. start a purchase


def test_start_purchase_creates_pending_tx_in_grant_content_space():
    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            invoice = await start_star_purchase(db, telegram_id=100, scope=SCOPE_FILM, content_id=42, price=75)
            # a PENDING Stars ledger row was written
            tx = (await db.execute(select(Transaction))).scalar_one()
            assert tx.provider == STARS_PROVIDER
            assert tx.status == "pending"
            assert tx.currency == STARS_CURRENCY
            assert tx.amount_minor == 75
            assert tx.user_ref == 100
            # content_id stored VERBATIM as the numeric catalog id → the SAME integer space has_active_grant reads
            assert tx.content_id == 42
            assert isinstance(tx.content_id, int)
            # provider_ref = the server order id; the invoice payload carries it and NOT the price
            assert tx.provider_ref == invoice.order_id
            assert decode_payload(invoice.payload) == invoice.order_id
            assert "75" not in invoice.payload  # price is never in the payload
            # Stars invoice shape: XTR + empty provider_token
            assert invoice.currency == STARS_CURRENCY
            assert invoice.provider_token == STARS_PROVIDER_TOKEN == ""
            assert invoice.prices[0].amount == 75
        await engine.dispose()

    asyncio.run(_flow())


def test_start_purchase_premium_is_content_agnostic():
    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            # even if a content_id is passed, a premium order is broad → content_id forced NULL
            await start_star_purchase(db, telegram_id=101, scope=SCOPE_PREMIUM, content_id=42, price=150)
            tx = (await db.execute(select(Transaction))).scalar_one()
            assert tx.scope == SCOPE_PREMIUM
            assert tx.content_id is None
        await engine.dispose()

    asyncio.run(_flow())


def test_start_purchase_film_requires_content_id():
    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            raised = False
            try:
                await start_star_purchase(db, telegram_id=102, scope=SCOPE_FILM, content_id=None, price=10)
            except ValueError:
                raised = True
            assert raised, "a film purchase with no content_id must raise"
            assert await _tx_count(db) == 0  # nothing persisted on the bad call
        await engine.dispose()

    asyncio.run(_flow())


# ----------------------------------------------------------------------------- 2. pre_checkout validation


def test_pre_checkout_accepts_known_order_with_matching_amount():
    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            invoice = await start_star_purchase(db, telegram_id=200, scope=SCOPE_FILM, content_id=7, price=60)
            result = await handle_pre_checkout(
                db, telegram_id=200, payload=invoice.payload, total_amount=60, currency="XTR"
            )
            assert result.ok is True
            # NEVER grants at pre_checkout
            assert await _grant_count(db) == 0
            assert await has_active_grant(db, 200, SCOPE_FILM, 7) is False
        await engine.dispose()

    asyncio.run(_flow())


def test_pre_checkout_rejects_wrong_amount():
    """payload-over-amount: a client-echoed amount that disagrees with the server order is rejected."""

    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            invoice = await start_star_purchase(db, telegram_id=201, scope=SCOPE_FILM, content_id=7, price=60)
            result = await handle_pre_checkout(
                db, telegram_id=201, payload=invoice.payload, total_amount=1, currency="XTR"
            )
            assert result.ok is False
            assert result.error == "amount_mismatch"
            assert await _grant_count(db) == 0
        await engine.dispose()

    asyncio.run(_flow())


def test_pre_checkout_rejects_unknown_and_malformed_payload():
    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            # a well-formed envelope pointing at no order
            unknown = await handle_pre_checkout(
                db, telegram_id=1, payload=encode_payload("ord_nope"), total_amount=1, currency="XTR"
            )
            assert unknown.ok is False and unknown.error == "unknown_order"
            # a foreign/malformed payload
            malformed = await handle_pre_checkout(
                db, telegram_id=1, payload="not-our-payload", total_amount=1, currency="XTR"
            )
            assert malformed.ok is False and malformed.error == "malformed_payload"
        await engine.dispose()

    asyncio.run(_flow())


def test_pre_checkout_rejects_non_owner_before_charge():
    """FIX 2 (charge-then-deny gap): a payer holding someone else's (unguessable) payload is rejected at
    pre_checkout — never charged for an order finalize would refuse."""

    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            invoice = await start_star_purchase(db, telegram_id=202, scope=SCOPE_FILM, content_id=7, price=60)
            # a DIFFERENT user tries to check out against 202's order → not-ok, no charge
            result = await handle_pre_checkout(
                db, telegram_id=999, payload=invoice.payload, total_amount=60, currency="XTR"
            )
            assert result.ok is False
            assert result.error == "wrong_user"
            assert await _grant_count(db) == 0
        await engine.dispose()

    asyncio.run(_flow())


# ----------------------------------------------------------------------------- 3. successful_payment → grant


def test_successful_payment_marks_paid_and_grants():
    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            invoice = await start_star_purchase(db, telegram_id=300, scope=SCOPE_FILM, content_id=42, price=90)
            result = await finalize_stars_payment(
                db,
                telegram_id=300,
                payload=invoice.payload,
                charge_id="charge-A",
                total_amount=90,
                currency="XTR",
            )
            assert result.status == "granted"
            assert result.granted is True
            # the order was re-keyed to the charge id + marked paid
            assert result.transaction is not None
            assert result.transaction.provider_ref == "charge-A"
            assert result.transaction.status == "paid"
            # the grant is LIVE for exactly this film
            assert await has_active_grant(db, 300, SCOPE_FILM, 42) is True
            assert await has_active_grant(db, 300, SCOPE_FILM, 43) is False  # a different film
            assert await _tx_count(db) == 1
            assert await _grant_count(db) == 1
        await engine.dispose()

    asyncio.run(_flow())


def test_successful_payment_premium_grants_broadly():
    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            invoice = await start_star_purchase(db, telegram_id=301, scope=SCOPE_PREMIUM, price=150)
            result = await finalize_stars_payment(
                db, telegram_id=301, payload=invoice.payload, charge_id="charge-P", total_amount=150, currency="XTR"
            )
            assert result.granted is True
            assert result.grant is not None
            assert result.grant.scope == SCOPE_PREMIUM
            assert result.grant.content_id is None  # broad
            assert result.grant.expires_at is not None  # dated window (config placeholder)
            assert await has_active_grant(db, 301, SCOPE_PREMIUM) is True
            assert await has_active_grant(db, 301, SCOPE_PREMIUM, 999) is True  # any content while premium
        await engine.dispose()

    asyncio.run(_flow())


def test_successful_payment_replay_is_idempotent():
    """A Telegram retry of the SAME charge id converges to one tx + one grant — no double-grant (SP2 REQUIRE #3/#4)."""

    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            invoice = await start_star_purchase(db, telegram_id=302, scope=SCOPE_FILM, content_id=55, price=40)
            first = await finalize_stars_payment(
                db, telegram_id=302, payload=invoice.payload, charge_id="charge-R", total_amount=40, currency="XTR"
            )
            second = await finalize_stars_payment(  # the retry
                db, telegram_id=302, payload=invoice.payload, charge_id="charge-R", total_amount=40, currency="XTR"
            )
            assert first.status == "granted"
            assert second.status == "replay"
            assert first.transaction is not None and second.transaction is not None
            assert first.grant is not None and second.grant is not None
            assert first.transaction.id == second.transaction.id  # same ledger row
            assert first.grant.id == second.grant.id  # same grant
            assert await _tx_count(db) == 1
            assert await _grant_count(db) == 1
            assert await has_active_grant(db, 302, SCOPE_FILM, 55) is True
        await engine.dispose()

    asyncio.run(_flow())


def test_successful_payment_unknown_order_is_rejected_no_grant():
    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            # a successful_payment whose payload maps to no pending order → rejected, NEVER grants
            result = await finalize_stars_payment(
                db,
                telegram_id=303,
                payload=encode_payload("ord_ghost"),
                charge_id="charge-X",
                total_amount=10,
                currency="XTR",
            )
            assert result.status == "unknown_order"
            assert result.granted is False
            assert await _grant_count(db) == 0
        await engine.dispose()

    asyncio.run(_flow())


def test_successful_payment_wrong_user_is_rejected_no_grant():
    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            invoice = await start_star_purchase(db, telegram_id=304, scope=SCOPE_FILM, content_id=8, price=10)
            # a different user pays for someone else's order → rejected, no grant
            result = await finalize_stars_payment(
                db, telegram_id=999, payload=invoice.payload, charge_id="charge-W", total_amount=10, currency="XTR"
            )
            assert result.status == "wrong_user"
            assert result.granted is False
            assert await _grant_count(db) == 0
        await engine.dispose()

    asyncio.run(_flow())


# ----------------------------------------------------------------------------- non-paid grant guard (FIX 1)


def test_grant_for_paid_refuses_non_paid_tx():
    """FIX 1: the paid-status guard is an explicit raise (not a `python -O`-strippable assert) — a pending or
    refunded tx must never reach the grant-write path."""

    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            await start_star_purchase(db, telegram_id=700, scope=SCOPE_FILM, content_id=5, price=10)
            pending = (await db.execute(select(Transaction))).scalar_one()
            assert pending.status == "pending"
            raised = False
            try:
                await _grant_for_paid(db, pending)
            except StarsPaymentError:
                raised = True
            assert raised, "granting a non-paid tx must raise"
            assert await _grant_count(db) == 0

            # a refunded tx is likewise refused
            pending.status = "refunded"
            refunded_raised = False
            try:
                await _grant_for_paid(db, pending)
            except StarsPaymentError:
                refunded_raised = True
            assert refunded_raised
            assert await _grant_count(db) == 0
        await engine.dispose()

    asyncio.run(_flow())


# ----------------------------------------------------------------------------- reconcile with the gate read side


def test_purchased_film_grants_gate_access_via_default_reader():
    """SP2 REQUIRE #1 reconcile: the content_id the Stars flow writes is exactly what the gate READ coerces &
    reads, so a purchased film grants access to THAT film through the production grant-reader."""

    async def _flow():
        engine, Session = await _new_db()
        original = database_mod.async_session
        database_mod.async_session = (
            Session  # _default_grant_reader lazy-imports app.infrastructure.database.async_session
        )
        try:
            async with Session() as db:
                invoice = await start_star_purchase(db, telegram_id=600, scope=SCOPE_FILM, content_id=42, price=30)
                await finalize_stars_payment(
                    db, telegram_id=600, payload=invoice.payload, charge_id="charge-G", total_amount=30, currency="XTR"
                )
            # the gate read coerces the public str tezkino_id "42" → numeric 42 and finds the grant
            assert await _default_grant_reader(600, SCOPE_FILM, "42") is True
            assert await _default_grant_reader(600, SCOPE_FILM, "43") is False  # a different film
            assert await _default_grant_reader(999, SCOPE_FILM, "42") is False  # a different viewer
        finally:
            database_mod.async_session = original
            await engine.dispose()

    asyncio.run(_flow())


# ----------------------------------------------------------------------------- dispatcher wiring


def test_payments_router_wired_into_dispatcher():
    dp = build_dispatcher()
    assert "payments" in [r.name for r in dp.sub_routers]
