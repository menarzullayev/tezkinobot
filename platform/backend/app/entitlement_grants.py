"""Platform-owned payment grant logic — the ledger→entitlement bridge (ADR-018 build step 3).

`apply_paid_transaction` turns a persisted `Transaction` (the immutable provider-payment ledger row) into an
`EntitlementGrant` (the single LIVE gate-read source). `has_active_grant` is the gate read the paid gates
(`PayPerFilmGate` / `PremiumGate`) consult at ticket time — a live DB read, NOT a JWT flag, so clawback and
expiry take effect immediately.

Both models live in `app.models` (platform store, ADR-003 — core stays payment-agnostic). This module owns only
the transaction logic; it mirrors `promo.py`: standalone async functions + session inject, the function owns its
transaction (commits), idempotency enforced at the DB level (a unique key + INSERT-if-absent + IntegrityError
swallow).

╔═══════════════════════════════════════════════════════════════════════════════════════════════════════════╗
║ GRANT-ONLY-VIA-WEBHOOK INVARIANT (ADR-018 §b — HARD, security-reviewed):                                   ║
║   `apply_paid_transaction` is the ONLY grant-write path. It MUST be called ONLY by the server-side          ║
║   `successful_payment` / provider webhook (Stars first, SP4), off an AUTHENTICATED Bot-API update whose     ║
║   amount was pre-checked against a server-stored order. NO client-facing HTTP endpoint may call it and      ║
║   there is intentionally NO "I paid" endpoint — a client can never mint itself a grant. Do not add one.     ║
╚═══════════════════════════════════════════════════════════════════════════════════════════════════════════╝
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .models import EntitlementGrant, Transaction
from .time_utils import as_naive_utc, utcnow

# Grant / transaction scope vocabulary (stored as plain strings). `entitlement.py`'s paid gates mirror these
# literals — keep the two in sync.
SCOPE_FILM = "film"  # one-time purchase of a single film (PPV) — content-specific grant
SCOPE_PREMIUM = "premium"  # subscription / broad access — content-agnostic grant


# ----------------------------------------------------------------------------- helpers


async def _find_grant_by_tx(db: AsyncSession, source_transaction_id: int) -> Optional[EntitlementGrant]:
    """The grant provenance-keyed on its source transaction (the idempotency read)."""
    return (
        await db.execute(
            select(EntitlementGrant).where(EntitlementGrant.source_transaction_id == source_transaction_id)
        )
    ).scalar_one_or_none()


def _resolve_expiry(
    scope: str, *, expires_at: Optional[datetime] = None, duration: Optional[timedelta] = None
) -> Optional[datetime]:
    """The grant's `expires_at`. Film (PPV) → NULL (perpetual, ADR-018); a future rental model would relax this.
    Premium/subscription → a dated window from an explicit `expires_at` or a `timedelta` (now + duration).

    A caller-supplied `expires_at` is normalized to naive-UTC (`as_naive_utc`) — a tz-aware value silently drops
    tzinfo on SQLite but crashes the asyncpg INSERT on Postgres (green-on-SQLite/broken-on-Postgres)."""
    if scope == SCOPE_FILM:
        return None
    if expires_at is not None:
        return as_naive_utc(expires_at)
    if duration is not None:
        return utcnow() + duration
    raise ValueError("a premium grant requires expires_at or a duration")


# ----------------------------------------------------------------------------- write (webhook-only)


async def apply_paid_transaction(
    db: AsyncSession,
    tx: Transaction,
    *,
    expires_at: Optional[datetime] = None,
    duration: Optional[timedelta] = None,
) -> EntitlementGrant:
    """Materialize the `EntitlementGrant` for a paid `Transaction`. IDEMPOTENT + grant-only-via-webhook (see the
    module banner) — call ONLY from the server payment webhook.

    Idempotency (ADR-018 §d): the grant is keyed on `source_transaction_id` (UNIQUE). A replay of the same
    transaction re-reads and returns the EXISTING grant — never a second grant, never a stacked expiry. The flow
    mirrors `promo.redeem`: fast-path re-read → INSERT inside a SAVEPOINT → on the unique violation (a concurrent
    replay won) roll the savepoint back and re-read the winner.

    For PPV: `scope='film'`, `content_id` taken from the tx, `expires_at=NULL` (perpetual). For premium:
    `scope='premium'`, `content_id=NULL`, `expires_at` from `expires_at`/`duration`. The tx should already be
    persisted (the webhook commits the ledger row first); if it is not, it is flushed into the current
    transaction and committed here on success.
    """
    if tx.id is None:  # defensive: the webhook commits the ledger row first, but flush so the grant can FK it
        db.add(tx)
        await db.flush()

    existing = await _find_grant_by_tx(db, tx.id)
    if existing is not None:
        return existing  # idempotent replay: already granted → return it, never double-grant / re-stack expiry

    grant = EntitlementGrant(
        user_ref=tx.user_ref,
        scope=tx.scope,
        content_id=tx.content_id if tx.scope == SCOPE_FILM else None,
        source_transaction_id=tx.id,
        expires_at=_resolve_expiry(tx.scope, expires_at=expires_at, duration=duration),
    )
    db.add(grant)
    try:
        async with db.begin_nested():  # SAVEPOINT — isolate the grant INSERT so a conflict rolls back only it
            await db.flush()  # trips uq_grant_source_transaction if a concurrent replay inserted first
    except IntegrityError:
        # A concurrent apply already granted this tx → the savepoint rolled our insert back; re-read the winner.
        winner = await _find_grant_by_tx(db, tx.id)
        if winner is not None:
            return winner
        raise  # not a duplicate-grant violation → surface it
    await db.commit()
    await db.refresh(grant)
    return grant


# ----------------------------------------------------------------------------- read (gate)


async def has_active_grant(db: AsyncSession, telegram_id: int, scope: str, content_id: Optional[int] = None) -> bool:
    """The gate read: does `telegram_id` hold a non-expired grant for `scope` (+ `content_id` for the film scope)?

    Live read (not a cached flag) so an expired/clawed-back grant denies immediately. `expires_at IS NULL` =
    perpetual (PPV); a dated value must be strictly in the future. Fail-closed: a film scope with no numeric
    content_id can't identify the film → False (never falls back to a broad match).
    """
    stmt = select(EntitlementGrant.id).where(
        EntitlementGrant.user_ref == telegram_id,
        EntitlementGrant.scope == scope,
        or_(EntitlementGrant.expires_at.is_(None), EntitlementGrant.expires_at > utcnow()),
    )
    if scope == SCOPE_FILM:
        if content_id is None:
            return False  # a film grant is content-specific — no id → fail closed (no broad-grant fallback)
        stmt = stmt.where(EntitlementGrant.content_id == content_id)
    else:
        stmt = stmt.where(EntitlementGrant.content_id.is_(None))  # premium / broad grant
    row = (await db.execute(stmt.limit(1))).first()
    return row is not None
