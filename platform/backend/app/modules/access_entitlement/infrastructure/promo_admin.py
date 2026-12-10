"""Promo-code queries of the admin API. Same statements, same session, same order as the former route helpers.

Functions run on the caller's session and never commit: the route owns the commit points.
"""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.access_entitlement.infrastructure.promo import PromoCode, PromoRedemption


async def promo_by_normalized_code(db: AsyncSession, normalized: str) -> PromoCode | None:
    return (await db.execute(select(PromoCode).where(PromoCode.code == normalized))).scalar_one_or_none()


async def promo_list_rows(
    db: AsyncSession,
    *,
    active_only: bool,
    campaign: str | None,
    limit: int,
    offset: int,
) -> list[tuple[PromoCode, int]]:
    """Codes with their redemption counts (one correlated subquery, no per-row round trip), newest first."""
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
    return [(promo, count) for promo, count in rows]


async def redemption_total(db: AsyncSession, promo_id: int) -> int:
    return (
        await db.execute(select(func.count(PromoRedemption.id)).where(PromoRedemption.promo_code_id == promo_id))
    ).scalar_one()


async def redemptions_page(db: AsyncSession, promo_id: int, limit: int, offset: int) -> list[PromoRedemption]:
    """One page of a code's redemptions, newest first."""
    result = await db.execute(
        select(PromoRedemption)
        .where(PromoRedemption.promo_code_id == promo_id)
        .order_by(PromoRedemption.redeemed_at.desc(), PromoRedemption.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result.scalars().all())
