"""aiogram Telegram Stars adapter — the Stars purchase → grant flow (ADR-018 step 4).

Three moments, mapped onto aiogram, but authored as testable async CORE functions the thin handlers wrap:

1. ``start_star_purchase`` — open a purchase: write a PENDING ``Transaction`` (``provider='stars'``,
   ``status='pending'``, ``provider_ref`` = a server-generated **order id**, ``currency='XTR'``,
   ``amount_minor`` = the price, ``content_id`` = the film's catalog numeric_id in the SAME integer space
   ``entitlement._numeric_content_ref`` reads) and build the aiogram invoice
   (``answer_invoice(currency='XTR', provider_token='')``) whose ``invoice_payload`` carries the **order id**,
   NEVER the price.
2. ``handle_pre_checkout`` — the ``pre_checkout_query`` validator: the payload must map to a KNOWN pending order
   and the client-echoed amount must equal the SERVER-stored ``Transaction.amount_minor``
   (**payload-over-amount** trust — the client-echoed amount is never trusted). Answers ``ok`` only if valid.
   NEVER grants.
3. ``finalize_stars_payment`` — the money moment (``successful_payment``): find-or-converge the ledger row on
   the charge id, mark it ``paid``, then ``apply_paid_transaction`` → grant. Fully idempotent: replaying the same
   ``telegram_payment_charge_id`` yields exactly one tx + one grant.

╔═══════════════════════════════════════════════════════════════════════════════════════════════════════════╗
║ TRUST BOUNDARY (ADR-018 §b/§c — HARD): the grant is written ONLY inside ``finalize_stars_payment``, off an   ║
║ AUTHENTICATED aiogram ``successful_payment`` update (a client cannot forge that to the bot). There is NO     ║
║ client "I paid" path, and a grant is NEVER written from ``handle_pre_checkout``. The payload is verified to  ║
║ map to the server's pending order and the amount is taken from the server, not the client.                  ║
╚═══════════════════════════════════════════════════════════════════════════════════════════════════════════╝

Credential-free: the handlers are wired into the dispatcher but stay DORMANT until go-live — no live invoice is
sent without a purchase trigger, and a real ``successful_payment`` needs the running bot + real Stars. This
module makes the logic exist and be unit-tested with synthetic payloads.
"""

from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass, field
from datetime import timedelta

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import LabeledPrice, Message, PreCheckoutQuery
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.infrastructure.database import async_session
from app.modules.access_entitlement.infrastructure.entitlement_grants import (
    SCOPE_FILM,
    SCOPE_PREMIUM,
    apply_paid_transaction,
)
from app.infrastructure.models import EntitlementGrant, Transaction
from .i18n import t

logger = logging.getLogger("tezkino.tgbot.payments")
settings = get_settings()

# ── Stars vocabulary ──────────────────────────────────────────────────────────────────────────────────────
STARS_PROVIDER = "stars"  # Transaction.provider for a Telegram Stars payment
STARS_CURRENCY = "XTR"  # Telegram Stars currency code (amount is whole XTR — smallest unit)
STARS_PROVIDER_TOKEN = ""  # Stars require an EMPTY provider_token (ADR-014/ADR-018) — no merchant token
STATUS_PENDING = "pending"
STATUS_PAID = "paid"

# invoice_payload is `<PAYLOAD_PREFIX><order_id>` — a versioned envelope carrying ONLY the order id (never the
# price/amount). Prefixing lets us reject a foreign/malformed payload up front and evolve the format later.
_PAYLOAD_PREFIX = "tzk:1:"


class StarsPaymentError(Exception):
    """A Stars money-path invariant was violated (e.g. attempting to grant a non-paid transaction)."""


# ── payload / order-id helpers ──────────────────────────────────────────────────────────────────────────────


def _new_order_id() -> str:
    """A server-generated, unguessable order id (the pending Transaction's provider_ref before the charge)."""
    return "ord_" + secrets.token_urlsafe(16)


def encode_payload(order_id: str) -> str:
    """Wrap an order id into the invoice_payload envelope (order id only — the price is NEVER in the payload)."""
    return f"{_PAYLOAD_PREFIX}{order_id}"


def decode_payload(payload: str | None) -> str | None:
    """Extract the order id from an invoice_payload, or None if it isn't one of ours (foreign/malformed)."""
    if not payload or not payload.startswith(_PAYLOAD_PREFIX):
        return None
    order_id = payload[len(_PAYLOAD_PREFIX) :]
    return order_id or None


def default_star_price(scope: str) -> int:
    """Fallback price (XTR) when a caller doesn't pass one. DEV PLACEHOLDER only — the real price ladder /
    free-limit model is a deferred PO sub-decision (ADR-018 §18.4); callers pass an explicit `price`."""
    return settings.stars_default_price_xtr


# ── result types ────────────────────────────────────────────────────────────────────────────────────────────


@dataclass
class StarInvoice:
    """The built (but unsent) Stars invoice + the pending order it reserves. `send_star_invoice` turns it into
    an aiogram `answer_invoice`. Pure data → the build step is unit-testable without a live bot."""

    order_id: str
    payload: str
    title: str
    description: str
    prices: list[LabeledPrice]
    currency: str = STARS_CURRENCY
    provider_token: str = STARS_PROVIDER_TOKEN


@dataclass
class StarPaymentResult:
    """Outcome of `finalize_stars_payment`. `granted` iff a live grant now exists for the payer."""

    status: str  # granted | replay | unknown_order | wrong_user
    transaction: Transaction | None = None
    grant: EntitlementGrant | None = None
    detail: str = ""

    @property
    def granted(self) -> bool:
        return self.grant is not None


@dataclass
class PreCheckoutResult:
    """Outcome of `handle_pre_checkout`. `ok` → answer ok=True; else answer ok=False with `error`."""

    ok: bool
    error: str = ""
    order: Transaction | None = field(default=None, repr=False)


# ── DB reads ────────────────────────────────────────────────────────────────────────────────────────────────


async def _tx_by_ref(db: AsyncSession, provider_ref: str) -> Transaction | None:
    """The ledger row keyed on (provider='stars', provider_ref) — the idempotency read."""
    return (
        await db.execute(
            select(Transaction).where(Transaction.provider == STARS_PROVIDER, Transaction.provider_ref == provider_ref)
        )
    ).scalar_one_or_none()


async def _pending_order(db: AsyncSession, order_id: str) -> Transaction | None:
    """The PENDING order the payload names — the server-side known-order the pre_checkout / finalize validate
    against. Only a `status='pending'` Stars row keyed on this order id qualifies (a finalized order has been
    re-keyed to its charge id, so it no longer matches — that is what makes replay converge, not re-fire)."""
    row = await _tx_by_ref(db, order_id)
    if row is None or row.status != STATUS_PENDING:
        return None
    return row


# ── 1. start a purchase (pending order + invoice) ───────────────────────────────────────────────────────────


async def start_star_purchase(
    db: AsyncSession,
    *,
    telegram_id: int,
    scope: str,
    content_id: int | None = None,
    price: int | None = None,
    title: str | None = None,
    description: str | None = None,
) -> StarInvoice:
    """Open a Stars purchase: persist a PENDING `Transaction` and build the invoice (ADR-018 §4, SP2 REQUIRE #1).

    `telegram_id` is the VERIFIED payer. `scope` is film|premium. For a film, `content_id` is the catalog
    numeric_id (REQUIRED, stored verbatim in the SAME integer space `entitlement._numeric_content_ref` reads →
    the grant this later mints is found by `has_active_grant` for exactly this film). For premium, `content_id`
    is forced to NULL (a broad, content-agnostic grant). `price` is the XTR amount (config placeholder default);
    it is the business number — take it as input, do NOT bake a price ladder in here.

    The pending row's `provider_ref` is a server-generated order id; the invoice's `invoice_payload` carries
    that order id and NOTHING about the price — the amount lives ONLY server-side, so the client can never
    influence what it will be charged for (payload-over-amount, checked at pre_checkout + finalize).
    """
    if scope not in (SCOPE_FILM, SCOPE_PREMIUM):
        raise ValueError(f"unknown scope: {scope!r}")
    if scope == SCOPE_FILM:
        if content_id is None:
            raise ValueError("a film purchase requires a numeric content_id")
    else:  # premium is broad — never bound to a single film
        content_id = None

    resolved_price = price if price is not None else default_star_price(scope)
    if resolved_price < 1:  # Stars require a strictly positive whole-XTR amount
        raise ValueError("price must be a positive whole XTR amount")

    order_id = _new_order_id()
    tx = Transaction(
        user_ref=telegram_id,
        provider=STARS_PROVIDER,
        provider_ref=order_id,
        amount_minor=resolved_price,
        currency=STARS_CURRENCY,
        content_id=content_id,
        scope=scope,
        status=STATUS_PENDING,
    )
    db.add(tx)
    await db.commit()
    await db.refresh(tx)

    is_film = scope == SCOPE_FILM
    invoice_title = title or t("stars.film_title" if is_film else "stars.premium_title")
    invoice_desc = description or t("stars.film_desc" if is_film else "stars.premium_desc")
    prices = [LabeledPrice(label=t("stars.price_label"), amount=resolved_price)]
    return StarInvoice(
        order_id=order_id,
        payload=encode_payload(order_id),
        title=invoice_title,
        description=invoice_desc,
        prices=prices,
    )


async def send_star_invoice(message: Message, invoice: StarInvoice) -> None:
    """Send a built `StarInvoice` via aiogram. Stars = `provider_token=''` + `currency='XTR'` (ADR-018). Kept
    separate from `start_star_purchase` so the build/persist step stays unit-testable without a live bot."""
    await message.answer_invoice(
        title=invoice.title,
        description=invoice.description,
        payload=invoice.payload,
        currency=invoice.currency,
        prices=invoice.prices,
        provider_token=invoice.provider_token,
    )


# ── 2. pre_checkout validation (server-side known-order + amount) ────────────────────────────────────────────


async def handle_pre_checkout(
    db: AsyncSession, *, telegram_id: int, payload: str | None, total_amount: int, currency: str
) -> PreCheckoutResult:
    """Validate a pre_checkout SERVER-SIDE (ADR-018 §c, SP2 REQUIRE #2). NEVER grants.

    Approve ONLY when: the payload maps to a KNOWN pending order, the order belongs to the paying `telegram_id`,
    its currency is XTR, and the client-echoed `total_amount` equals the SERVER-stored `Transaction.amount_minor`
    (payload-over-amount — the server row is the source of truth, the echoed amount is only cross-checked, never
    trusted to set the price). Any mismatch or unknown/malformed payload → not-ok (Telegram then blocks the charge).

    The ownership check here closes a CHARGE-THEN-DENY gap: `finalize_stars_payment` also rejects a non-owner,
    but that fires AFTER the charge. Rejecting a non-owner at pre_checkout means a payer holding someone else's
    (unguessable) payload is never charged for what finalize would refuse.
    """
    order_id = decode_payload(payload)
    if order_id is None:
        return PreCheckoutResult(ok=False, error="malformed_payload")
    order = await _pending_order(db, order_id)
    if order is None:
        return PreCheckoutResult(ok=False, error="unknown_order")
    if order.user_ref != telegram_id:  # never let a non-owner be charged for someone else's order
        return PreCheckoutResult(ok=False, error="wrong_user", order=order)
    if currency != order.currency:
        return PreCheckoutResult(ok=False, error="currency_mismatch", order=order)
    if total_amount != order.amount_minor:  # payload-over-amount: reject a client-echoed amount that disagrees
        return PreCheckoutResult(ok=False, error="amount_mismatch", order=order)
    return PreCheckoutResult(ok=True, order=order)


# ── 3. successful_payment → grant (the money moment, idempotent) ─────────────────────────────────────────────


async def finalize_stars_payment(
    db: AsyncSession,
    *,
    telegram_id: int,
    payload: str | None,
    charge_id: str,
    total_amount: int,
    currency: str,
) -> StarPaymentResult:
    """Finalize a `successful_payment`: mark the order paid + write the grant (ADR-018 §b/§c/§d, SP2 REQUIRE #3/#4).

    IDEMPOTENT + grant-only-via-webhook (see the module banner). Flow:
      (0) fast-path — a row already keyed on this `telegram_payment_charge_id` means a Telegram RETRY: ensure it
          is paid + granted (idempotent) and return; never a second tx, never a second grant.
      (1) resolve the SERVER-side pending order the payload names. No pending order → REJECT with no grant (a
          `successful_payment` whose payload maps to no known order is never honored).
      (2) ownership guard: the order must belong to this payer.
      (3) FINALIZE: re-key the order's `provider_ref` to the charge id (the payment-event idempotency key,
          UNIQUE(provider, provider_ref)) and mark it `paid`, inside a SAVEPOINT so a concurrent retry that won
          the race converges (mirrors `apply_paid_transaction`). The grant is written off the SERVER amount, not
          `total_amount` (payload-over-amount).

    `total_amount`/`currency` are the CLIENT-echoed values — cross-checked for logging only; the grant is minted
    from the trusted server-stored order.
    """
    # (0) retry fast-path — this charge already finalized → idempotent re-grant.
    existing = await _tx_by_ref(db, charge_id)
    if existing is not None:
        grant = await _grant_for_paid(db, existing)
        return StarPaymentResult(status="replay", transaction=existing, grant=grant, detail="charge already finalized")

    # (1) known-order check — the payload must name a server-side PENDING order (never grant otherwise).
    order_id = decode_payload(payload)
    order = await _pending_order(db, order_id) if order_id is not None else None
    if order is None:
        logger.warning(
            "Stars finalize rejected: payload maps to no pending order (tg=%s, charge=%s)", telegram_id, charge_id
        )
        return StarPaymentResult(status="unknown_order", detail="payload does not map to a pending order")

    # (2) ownership — the paying user must own the order.
    if order.user_ref != telegram_id:
        logger.warning(
            "Stars finalize rejected: order %s belongs to %s not %s", order.provider_ref, order.user_ref, telegram_id
        )
        return StarPaymentResult(status="wrong_user", transaction=order, detail="order belongs to another user")

    if total_amount != order.amount_minor or currency != order.currency:
        # payload-over-amount: we STILL grant off the server amount, but a divergence is worth flagging.
        logger.warning(
            "Stars finalize amount/currency echo mismatch (order=%s server=%s%s client=%s%s) — granting off server value",
            order.provider_ref,
            order.amount_minor,
            order.currency,
            total_amount,
            currency,
        )

    # (3) finalize: re-key to the charge id + mark paid, converging on a concurrent retry.
    order.provider_ref = charge_id
    order.status = STATUS_PAID
    try:
        async with (
            db.begin_nested()
        ):  # SAVEPOINT — isolate the re-key so a UNIQUE(charge_id) conflict rolls back only it
            await db.flush()
    except IntegrityError:
        # A concurrent retry already finalized this charge → converge to the winner.
        await db.rollback()
        winner = await _tx_by_ref(db, charge_id)
        if winner is None:
            raise
        grant = await _grant_for_paid(db, winner)
        return StarPaymentResult(
            status="replay", transaction=winner, grant=grant, detail="converged on concurrent retry"
        )
    await db.commit()

    grant = await _grant_for_paid(db, order)
    return StarPaymentResult(status="granted", transaction=order, grant=grant)


async def _grant_for_paid(db: AsyncSession, tx: Transaction) -> EntitlementGrant:
    """Write (idempotently) the grant for a PAID Stars tx. Guards `status=='paid'` first (SP2 REQUIRE — apply
    only for paid). Premium gets a dated window (config placeholder); film is perpetual. `apply_paid_transaction`
    is the sole grant-write path and is itself idempotent on `source_transaction_id`."""
    # Explicit runtime guard (NOT `assert`, which `python -O` strips — a refunded-tx replay must never slip a
    # grant through in an optimized run). This is the last gate before the sole grant-write path.
    if tx.status != STATUS_PAID:
        raise StarsPaymentError(f"refusing to grant a non-paid tx (status={tx.status!r})")
    if tx.scope == SCOPE_PREMIUM:
        return await apply_paid_transaction(db, tx, duration=timedelta(days=settings.stars_premium_duration_days))
    return await apply_paid_transaction(db, tx)  # film → perpetual (expires_at NULL)


# ── aiogram wiring (dormant until go-live) ──────────────────────────────────────────────────────────────────

router = Router(name="payments")
# A Stars digital-goods purchase happens in the private chat with the bot; scope the message handler to private
# (parity with the funnel) so `from_user` is always set. pre_checkout_query has its own `from_user`, no chat.
router.message.filter(F.chat.type == ChatType.PRIVATE)


@router.pre_checkout_query()
async def on_pre_checkout(pre_checkout: PreCheckoutQuery) -> None:
    """Answer a pre_checkout_query after a SERVER-SIDE known-order + owner + amount check. Never grants."""
    async with async_session() as db:
        result = await handle_pre_checkout(
            db,
            telegram_id=pre_checkout.from_user.id,
            payload=pre_checkout.invoice_payload,
            total_amount=pre_checkout.total_amount,
            currency=pre_checkout.currency,
        )
    if result.ok:
        await pre_checkout.answer(ok=True)
    else:
        logger.info("pre_checkout rejected (%s) for tg=%s", result.error, pre_checkout.from_user.id)
        await pre_checkout.answer(ok=False, error_message=t("stars.pre_checkout_failed"))


@router.message(F.successful_payment)
async def on_successful_payment(message: Message) -> None:
    """The money moment: finalize the payment → grant (the ONLY grant-write path). Idempotent on the charge id."""
    # The F.successful_payment + private-chat filters guarantee both at runtime; this guard narrows the Optionals
    # for the type checker (and fails safe if the filters ever change) — never process a payment without a payer.
    if message.from_user is None or message.successful_payment is None:
        return
    sp = message.successful_payment
    async with async_session() as db:
        result = await finalize_stars_payment(
            db,
            telegram_id=message.from_user.id,
            payload=sp.invoice_payload,
            charge_id=sp.telegram_payment_charge_id,
            total_amount=sp.total_amount,
            currency=sp.currency,
        )
    if result.granted:
        await message.answer(t("stars.payment_ok"))
    else:
        logger.warning(
            "Stars payment not granted (%s) for tg=%s charge=%s",
            result.status,
            message.from_user.id,
            sp.telegram_payment_charge_id,
        )
        await message.answer(t("stars.payment_problem"))
