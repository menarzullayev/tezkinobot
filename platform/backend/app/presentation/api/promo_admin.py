"""Admin Promo — CRUD + attribution over the platform PromoCode domain (ADR-010 §18.1).

Ops-facing plumbing to mint reel codes and read attribution counts. Thin admin-gated delivery over the promo
service (``app.promo``) + the PLATFORM store — no business logic here (ADR-006): WHICH campaigns to run is
ops/PO data, the CRUD is not. Every route requires the ADMIN_TOKEN bearer (``require_admin``, fail-closed).

Deliberately NO redeem endpoint: redemption is the bot/funnel path (``app.modules.access_entitlement.infrastructure.promo.redeem``), not an admin action.
Read DTOs are clean projections (``from_attributes``) — never the ORM object — even though nothing here is
secret. ``expires_at`` is passed through to the service, which coerces tz-aware → naive UTC (``as_naive_utc``).
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.presentation.api.deps.admin_auth import require_admin
from app.infrastructure.database import get_db
from app.modules.access_entitlement.domain.promo import DuplicatePromoCodeError, PromoCodeError, _normalize_code
from app.modules.access_entitlement.infrastructure.promo import PromoCode, PromoRedemption, create_promo_code

router = APIRouter(prefix="/admin/promo", tags=["Admin"], dependencies=[Depends(require_admin)])


# ----------------------------------------------------------------------------- DTOs


class PromoCodeCreate(BaseModel):
    """Create-request DTO. ``extra="forbid"`` blocks unknown/privileged fields (mass-assignment defense).

    ``max_uses`` is intentionally NOT bounded here (>=1) so the service owns that rule and a 0 surfaces as a
    domain 400, not a schema 422. String ``max_length``s mirror the columns so an over-length value is a clean
    422 instead of a green-on-SQLite / broken-on-Postgres INSERT crash.
    """

    model_config = ConfigDict(extra="forbid")

    code: str = Field(max_length=64)
    content_id: int | None = None
    campaign: str | None = Field(default=None, max_length=255)
    source: str | None = Field(default=None, max_length=64)
    max_uses: int | None = None  # service validates >=1 (0 -> 400); None = unlimited
    expires_at: datetime | None = None  # service coerces tz-aware -> naive UTC
    is_active: bool = True


class PromoCodeToggle(BaseModel):
    """Soft enable/disable — the only mutable field ops needs (no destructive delete)."""

    model_config = ConfigDict(extra="forbid")

    is_active: bool


class PromoCodeRead(BaseModel):
    """Read DTO — the code's own fields (a clean projection, not the ORM object)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    content_id: int | None = None
    campaign: str | None = None
    source: str | None = None
    max_uses: int | None = None
    uses_count: int
    expires_at: datetime | None = None
    is_active: bool
    created_at: datetime


class PromoCodeListItem(PromoCodeRead):
    """List row = the code fields + attribution count (PromoRedemption rows for this code)."""

    redemption_count: int


class PromoRedemptionRead(BaseModel):
    """One attribution row: who (user_ref) redeemed, the routed content, and when."""

    model_config = ConfigDict(from_attributes=True)

    user_ref: int
    content_id: int | None = None
    redeemed_at: datetime


class PromoCodeDetail(PromoCodeRead):
    """Detail = the code fields + its (bounded, paginated) redemptions."""

    redemption_count: int
    redemptions: list[PromoRedemptionRead]


# ----------------------------------------------------------------------------- helpers


async def _get_by_code(db: AsyncSession, code: str) -> PromoCode | None:
    """Resolve a code the same way the domain stores it (trim + UPPERCASE)."""
    normalized = _normalize_code(code)
    return (await db.execute(select(PromoCode).where(PromoCode.code == normalized))).scalar_one_or_none()


# ----------------------------------------------------------------------------- endpoints


@router.post("", response_model=PromoCodeRead)
async def create_promo(payload: PromoCodeCreate, db: AsyncSession = Depends(get_db)) -> PromoCodeRead:
    """Mint a promo code. Duplicate -> 409; a domain rule violation (e.g. max_uses 0, blank code) -> 400."""
    try:
        promo = await create_promo_code(
            db,
            code=payload.code,
            content_id=payload.content_id,
            campaign=payload.campaign,
            source=payload.source,
            max_uses=payload.max_uses,
            expires_at=payload.expires_at,
            is_active=payload.is_active,
        )
    except DuplicatePromoCodeError:
        raise HTTPException(status_code=409, detail="Promo code already exists")
    except PromoCodeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return PromoCodeRead.model_validate(promo)


@router.get("", response_model=list[PromoCodeListItem])
async def list_promos(
    active_only: bool = Query(False, description="Only codes with is_active = true"),
    campaign: str | None = Query(None, description="Exact-match campaign filter"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0, le=100_000),
    db: AsyncSession = Depends(get_db),
) -> list[PromoCodeListItem]:
    """List codes with attribution counts, newest first. Correlated subquery avoids a per-row round-trip."""
    redemption_count = (
        select(func.count(PromoRedemption.id))
        .where(PromoRedemption.promo_code_id == PromoCode.id)
        .correlate(PromoCode)
        .scalar_subquery()
    )
    stmt = select(PromoCode, redemption_count.label("redemption_count"))
    if active_only:
        stmt = stmt.where(PromoCode.is_active.is_(True))
    if campaign is not None:
        stmt = stmt.where(PromoCode.campaign == campaign)
    # id desc as a stable tiebreaker so equal created_at instants (fast test inserts) still page deterministically.
    stmt = stmt.order_by(PromoCode.created_at.desc(), PromoCode.id.desc()).limit(limit).offset(offset)

    rows = (await db.execute(stmt)).all()
    return [
        PromoCodeListItem(**PromoCodeRead.model_validate(promo).model_dump(), redemption_count=count)
        for promo, count in rows
    ]


@router.get("/{code}", response_model=PromoCodeDetail)
async def get_promo_detail(
    code: str = Path(..., description="Promo code (case-insensitive; normalized like the domain)"),
    limit: int = Query(50, ge=1, le=200, description="Redemptions page size"),
    offset: int = Query(0, ge=0, le=100_000),
    db: AsyncSession = Depends(get_db),
) -> PromoCodeDetail:
    """One code + its (bounded) redemptions, newest first. Unknown code -> 404."""
    promo = await _get_by_code(db, code)
    if promo is None:
        raise HTTPException(status_code=404, detail="Promo code not found")

    total = (
        await db.execute(select(func.count(PromoRedemption.id)).where(PromoRedemption.promo_code_id == promo.id))
    ).scalar_one()
    reds = (
        (
            await db.execute(
                select(PromoRedemption)
                .where(PromoRedemption.promo_code_id == promo.id)
                .order_by(PromoRedemption.redeemed_at.desc(), PromoRedemption.id.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return PromoCodeDetail(
        **PromoCodeRead.model_validate(promo).model_dump(),
        redemption_count=total,
        redemptions=[PromoRedemptionRead.model_validate(r) for r in reds],
    )


@router.patch("/{code}", response_model=PromoCodeRead)
async def toggle_promo(
    payload: PromoCodeToggle,
    code: str = Path(..., description="Promo code (case-insensitive)"),
    db: AsyncSession = Depends(get_db),
) -> PromoCodeRead:
    """Soft enable/disable a code (ops kill-switch). Unknown code -> 404."""
    promo = await _get_by_code(db, code)
    if promo is None:
        raise HTTPException(status_code=404, detail="Promo code not found")
    promo.is_active = payload.is_active
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=404, detail="Promo code not found")
    await db.refresh(promo)
    return PromoCodeRead.model_validate(promo)
