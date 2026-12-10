"""Admin metrics over the access tables (promo redemptions, paid transactions, entitlement grants).

Same statements as the former admin section; read-only, each function runs on the caller's session.
"""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models import EntitlementGrant, Transaction
from app.modules.access_entitlement.infrastructure.promo import PromoRedemption


async def count_promo_redemptions_since(db: AsyncSession, since: datetime) -> int | None:
    value: int | None = await db.scalar(
        select(func.count()).select_from(PromoRedemption).where(PromoRedemption.redeemed_at >= since)
    )
    return value


async def paid_totals_by_scope(db: AsyncSession) -> list[tuple[str, int, int]]:
    """(scope, paid count, summed amount_minor) per scope. Amounts are not converted between currencies."""
    rows = (
        await db.execute(
            select(Transaction.scope, func.count(), func.coalesce(func.sum(Transaction.amount_minor), 0))
            .where(Transaction.status == "paid")
            .group_by(Transaction.scope)
        )
    ).all()
    return [(scope, cnt, total) for scope, cnt, total in rows]


async def count_active_grants(db: AsyncSession, now: datetime) -> int | None:
    value: int | None = await db.scalar(
        select(func.count())
        .select_from(EntitlementGrant)
        .where((EntitlementGrant.expires_at.is_(None)) | (EntitlementGrant.expires_at > now))
    )
    return value
