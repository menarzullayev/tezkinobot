"""Admin metrics counts over the identity tables (users, login codes). Same statements as the former admin section.

Read-only; each function runs on the caller's session.
"""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models import LoginCode, User


async def count_users_created_since(db: AsyncSession, since: datetime) -> int | None:
    value: int | None = await db.scalar(select(func.count()).select_from(User).where(User.created_at >= since))
    return value


async def count_users_active_since(db: AsyncSession, since: datetime) -> int | None:
    value: int | None = await db.scalar(select(func.count()).select_from(User).where(User.last_active >= since))
    return value


async def count_login_codes_since(db: AsyncSession, since: datetime) -> int | None:
    value: int | None = await db.scalar(
        select(func.count()).select_from(LoginCode).where(LoginCode.created_at >= since)
    )
    return value
