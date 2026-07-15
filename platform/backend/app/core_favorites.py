"""EP-2 core favorites seam (ADR-004 phased, NON-BREAKING) — mirrors `core_resume`.

Server-side "Sevimlilar" over the canonical `core.db.models.Favorite`, keyed by telegram_id + mediacontent.
The web/bot/Mini-App favorites list becomes one durable, cross-device store instead of per-device localStorage.
Idempotent add (UniqueConstraint on user+content); remove is a no-op when absent. Caller commits.
"""

from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.db.models.library import Favorite


async def list_favorites(core_db: AsyncSession, telegram_id: int) -> list[Favorite]:
    """Foydalanuvchining sevimlilari (eng yangi avval), kontent bilan."""
    stmt = (
        select(Favorite)
        .where(Favorite.user_telegram_id == telegram_id)
        .options(selectinload(Favorite.mediacontent))
        .order_by(Favorite.created_at.desc())
    )
    return list((await core_db.execute(stmt)).scalars().all())


async def get_favorite(core_db: AsyncSession, telegram_id: int, mediacontent_id: int) -> Optional[Favorite]:
    stmt = select(Favorite).where(
        Favorite.user_telegram_id == telegram_id,
        Favorite.mediacontent_id == mediacontent_id,
    )
    return (await core_db.execute(stmt)).scalar_one_or_none()


async def add_favorite(core_db: AsyncSession, telegram_id: int, mediacontent_id: int) -> Favorite:
    """Sevimli qo'shadi (idempotent — mavjud bo'lsa o'shani qaytaradi). Commit — chaqiruvchi zimmasida.

    Check-then-act poyga: bir vaqtda ikkinchi INSERT `uq_favorite_user_content`ga urilsa, SAVEPOINT ichida
    qaytariladi (faqat shu insert) va yutgan qatorni qayta o'qiydi — 500 emas, idempotent (files.py naqshi)."""
    row = await get_favorite(core_db, telegram_id, mediacontent_id)
    if row is None:
        try:
            async with core_db.begin_nested():
                row = Favorite(user_telegram_id=telegram_id, mediacontent_id=mediacontent_id)
                core_db.add(row)
                await core_db.flush()
        except IntegrityError:
            row = await get_favorite(core_db, telegram_id, mediacontent_id)
            if row is None:
                raise
    return row


async def remove_favorite(core_db: AsyncSession, telegram_id: int, mediacontent_id: int) -> bool:
    """Sevimlini o'chiradi. True = o'chirildi, False = topilmadi. Commit — chaqiruvchi zimmasida."""
    result = await core_db.execute(
        delete(Favorite).where(
            Favorite.user_telegram_id == telegram_id,
            Favorite.mediacontent_id == mediacontent_id,
        )
    )
    return (result.rowcount or 0) > 0
