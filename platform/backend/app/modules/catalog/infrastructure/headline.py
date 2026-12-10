"""Headline counts of the public catalogue for the bot's stats line (core database). Same statement as before."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


async def count_published_titles(core_db: AsyncSession) -> int:
    from core.db.models.media import MediaContent

    stmt = select(func.count(MediaContent.id)).where(MediaContent.is_published.is_(True))
    value: int = (await core_db.execute(stmt)).scalar_one()
    return value
