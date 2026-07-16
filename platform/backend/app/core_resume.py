"""Sprint 1.9 #2 (ADR-004 phased, NON-BREAKING): core resume seam (ResumePosition).

Platform's `WatchProgress` duplicates the resume JTBD (CONSTITUTION §2 — bitta manba). This adapter routes
resume through the canonical `core.db.models.ResumePosition`, keyed by telegram_id + mediacontent (+ episode).

Phase 1 (this): platform's `WatchProgress` table stays UNTOUCHED; core becomes the canonical resume store
(separate). Retiring `WatchProgress` (data migration + drop) is a later phase. Non-breaking + reversible.
"""

from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.db.models.library import ResumePosition


async def get_resume(
    core_db: AsyncSession,
    telegram_id: int,
    mediacontent_id: int,
    episode_id: Optional[int] = None,
) -> Optional[ResumePosition]:
    """Resume pozitsiyasi (telegram_id + kontent + epizod bo'yicha) yoki None."""
    stmt = select(ResumePosition).where(
        ResumePosition.user_telegram_id == telegram_id,
        ResumePosition.mediacontent_id == mediacontent_id,
    )
    stmt = stmt.where(
        ResumePosition.episode_id.is_(None)
        if episode_id is None
        else ResumePosition.episode_id == episode_id
    )
    return (await core_db.execute(stmt)).scalar_one_or_none()


async def upsert_resume(
    core_db: AsyncSession,
    telegram_id: int,
    mediacontent_id: int,
    position_seconds: int,
    episode_id: Optional[int] = None,
) -> ResumePosition:
    """Resume pozitsiyasini yaratadi/yangilaydi. Commit — chaqiruvchi zimmasida."""
    row = await get_resume(core_db, telegram_id, mediacontent_id, episode_id)
    if row is None:
        row = ResumePosition(
            user_telegram_id=telegram_id,
            mediacontent_id=mediacontent_id,
            episode_id=episode_id,
            position_seconds=position_seconds,
        )
        core_db.add(row)
        await core_db.flush()
    else:
        row.position_seconds = position_seconds
    return row
