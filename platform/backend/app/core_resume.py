"""Sprint 1.9 #2 (ADR-004 phased, NON-BREAKING): core resume seam (ResumePosition).

Platform's `WatchProgress` duplicates the resume JTBD (CONSTITUTION §2 — bitta manba). This adapter routes
resume through the canonical `core.db.models.ResumePosition`, keyed by telegram_id + profile_id +
mediacontent (+ episode).

Phase 1 (this): platform's `WatchProgress` table stays UNTOUCHED; core becomes the canonical resume store
(separate). Retiring `WatchProgress` (data migration + drop) is a later phase. Non-breaking + reversible.
"""



from core.db.models.library import ResumePosition
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession


async def get_resume(
    core_db: AsyncSession,
    telegram_id: int,
    profile_id: int,
    mediacontent_id: int,
    episode_id: int | None = None,
) -> ResumePosition | None:
    """Resume pozitsiyasi (telegram_id + profile + kontent + epizod bo'yicha) yoki None."""
    stmt = select(ResumePosition).where(
        ResumePosition.user_telegram_id == telegram_id,
        ResumePosition.profile_id == profile_id,
        ResumePosition.mediacontent_id == mediacontent_id,
    )
    stmt = stmt.where(
        ResumePosition.episode_id.is_(None) if episode_id is None else ResumePosition.episode_id == episode_id
    )
    return (await core_db.execute(stmt)).scalar_one_or_none()


async def upsert_resume(
    core_db: AsyncSession,
    telegram_id: int,
    profile_id: int,
    mediacontent_id: int,
    position_seconds: int,
    episode_id: int | None = None,
    duration_seconds: int | None = None,
) -> ResumePosition:
    """Resume pozitsiyasini yaratadi/yangilaydi. Commit — chaqiruvchi zimmasida."""
    row = await get_resume(core_db, telegram_id, profile_id, mediacontent_id, episode_id)
    if row is None:
        try:
            async with core_db.begin_nested():
                row = ResumePosition(
                    user_telegram_id=telegram_id,
                    profile_id=profile_id,
                    mediacontent_id=mediacontent_id,
                    episode_id=episode_id,
                    position_seconds=position_seconds,
                    duration_seconds=duration_seconds,
                )
                core_db.add(row)
                await core_db.flush()
            return row
        except IntegrityError:
            row = await get_resume(core_db, telegram_id, profile_id, mediacontent_id, episode_id)
            if row is None:
                raise
    row.position_seconds = position_seconds
    if duration_seconds is not None:
        row.duration_seconds = duration_seconds
    return row


async def list_resume(core_db: AsyncSession, telegram_id: int, profile_id: int) -> list[ResumePosition]:
    """Berilgan profilning resume pozitsiyalari (eng yangi avval), kontent bilan."""
    from sqlalchemy.orm import selectinload

    stmt = (
        select(ResumePosition)
        .where(
            ResumePosition.user_telegram_id == telegram_id,
            ResumePosition.profile_id == profile_id,
        )
        .options(selectinload(ResumePosition.mediacontent))
        .order_by(ResumePosition.updated_at.desc())
    )
    return list((await core_db.execute(stmt)).scalars().all())
