"""core epizod query'lari (watch) — audit-decoupled, aiogram-siz."""

import logging
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.db.models.media import Episode

logger = logging.getLogger(__name__)


async def get_episode(session: AsyncSession, episode_id: int) -> Optional[Episode]:
    """ID bo'yicha epizod."""
    return await session.get(Episode, episode_id)


async def get_all_episodes_for_series(session: AsyncSession, series_content_id: int) -> List[Episode]:
    """Serial epizodlari — fasl/tartib bo'yicha saralangan (playable ro'yxat)."""
    stmt = (
        select(Episode)
        .where(Episode.series_content_id == series_content_id)
        .order_by(Episode.season_number, Episode.episode_number)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())
