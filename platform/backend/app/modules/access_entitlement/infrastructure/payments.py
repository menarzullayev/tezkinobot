"""Telegram Stars ledger queries (Transaction rows). Same statement, same session as the former helper.

Runs on the caller's session and never commits: the payment handler owns the commit points.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models import Transaction


async def tx_by_provider_ref(db: AsyncSession, provider: str, provider_ref: str) -> Transaction | None:
    """The ledger row keyed on (provider, provider_ref) - the idempotency read."""
    return (
        await db.execute(
            select(Transaction).where(Transaction.provider == provider, Transaction.provider_ref == provider_ref)
        )
    ).scalar_one_or_none()
