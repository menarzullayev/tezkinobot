"""Account and login-code queries of the identity module. Same statements, same session, same order as the routes.

Functions run on the caller's session and never commit: the route owns the commit points. The claim keeps its
single DELETE ... WHERE, because the rowcount of that statement is the race guard (SEC9).
"""

from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.engine import Result
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models import LoginCode, User


async def user_by_telegram_id(db: AsyncSession, telegram_id: int | None) -> User | None:
    result = await db.execute(select(User).where(User.telegram_id == telegram_id))
    return result.scalar_one_or_none()


async def login_code_by_code(db: AsyncSession, code: str) -> LoginCode | None:
    result = await db.execute(select(LoginCode).where(LoginCode.code == code))
    return result.scalar_one_or_none()


async def delete_login_code(db: AsyncSession, code: str) -> None:
    await db.execute(delete(LoginCode).where(LoginCode.code == code))


async def claim_login_code(db: AsyncSession, code: str, now: datetime) -> Result[Any]:
    """Atomically consume a login code; the caller reads the rowcount (exactly one concurrent verify wins)."""
    return await db.execute(
        delete(LoginCode).where(
            LoginCode.code == code,
            LoginCode.telegram_id.is_not(None),
            LoginCode.expires_at >= now,
        )
    )


async def count_users(db: AsyncSession) -> int:
    """Every account (the headline's viewer count)."""
    value: int = (await db.execute(select(func.count(User.id)))).scalar_one()
    return value
