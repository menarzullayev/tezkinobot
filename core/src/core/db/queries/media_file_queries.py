"""core media-fayl query'lari (watch stream manbasi) — audit-decoupled, aiogram-siz."""

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.db.models.media import MediaFile

logger = logging.getLogger(__name__)


async def get_media_files_for_content(
    session: AsyncSession, mediacontent_id: int
) -> list[MediaFile]:
    """Kontentning media fayllari (instant-watch uchun file_id/type/size)."""
    stmt = (
        select(MediaFile)
        .where(MediaFile.mediacontent_id == mediacontent_id)
        .order_by(MediaFile.created_at)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())
