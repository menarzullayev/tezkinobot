"""Platform-owned auth/session domain (Sprint 1.9, #3).

`auth_version` (JWT global-logout counter) `User` identity modelidan ajratilib, shu domenga ko'chirildi.
Bu identity (kelajakda `core.users`) va auth/session konsernini ajratadi (ADR-004): core auth'ni bilmaydi.
Xatti-harakat identical — `get_auth_version` mavjud bo'lmagan session uchun 0 qaytaradi (eski `User.auth_version` default = 0).
"""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Integer, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .time_utils import utcnow


class AuthSession(Base):
    """Foydalanuvchining auth/session holati (telegram_id bo'yicha). `auth_version` = global-logout hisoblagichi."""

    __tablename__ = "auth_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    telegram_id: Mapped[int] = mapped_column(
        BigInteger, unique=True, nullable=False, index=True
    )
    auth_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )


async def get_or_create_auth_session(db: AsyncSession, telegram_id: int) -> AuthSession:
    """telegram_id uchun auth-session'ni oladi yoki yaratadi (flush qiladi; commit — chaqiruvchi zimmasida)."""
    row = (
        await db.execute(
            select(AuthSession).where(AuthSession.telegram_id == telegram_id)
        )
    ).scalar_one_or_none()
    if row is None:
        row = AuthSession(telegram_id=telegram_id, auth_version=0)
        db.add(row)
        await db.flush()
    return row


async def get_auth_version(db: AsyncSession, telegram_id: int) -> int:
    """Joriy auth_version (session yo'q bo'lsa 0 — eski `User.auth_version` default bilan bir xil)."""
    version = (
        await db.execute(
            select(AuthSession.auth_version).where(
                AuthSession.telegram_id == telegram_id
            )
        )
    ).scalar_one_or_none()
    return version if version is not None else 0


async def bump_auth_version(db: AsyncSession, telegram_id: int) -> int:
    """auth_version'ni oshiradi (global logout). ORM mutatsiyasi — commit chaqiruvchi zimmasida (eski pattern bilan bir xil)."""
    row = await get_or_create_auth_session(db, telegram_id)
    row.auth_version += 1
    db.add(row)
    return row.auth_version
