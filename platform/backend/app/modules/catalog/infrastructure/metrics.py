"""Admin metrics over the public-title catalogue and the complaint queue. Same statements as the former admin section."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models import Complaint, PublicTitle


async def count_public_titles(db: AsyncSession) -> int | None:
    value: int | None = await db.scalar(select(func.count()).select_from(PublicTitle))
    return value


async def count_active_public_titles(db: AsyncSession) -> int | None:
    value: int | None = await db.scalar(
        select(func.count()).select_from(PublicTitle).where(PublicTitle.is_active.is_(True))
    )
    return value


async def count_takedown_public_titles(db: AsyncSession) -> int | None:
    value: int | None = await db.scalar(
        select(func.count()).select_from(PublicTitle).where(PublicTitle.is_active.is_(False))
    )
    return value


async def public_title_counts_by_source(db: AsyncSession) -> list[tuple[str, int]]:
    rows = (await db.execute(select(PublicTitle.source_type, func.count()).group_by(PublicTitle.source_type))).all()
    return [(src, cnt) for src, cnt in rows]


async def count_free_public_titles(db: AsyncSession) -> int | None:
    value: int | None = await db.scalar(
        select(func.count()).select_from(PublicTitle).where(PublicTitle.access_policy == "free_public")
    )
    return value


async def count_open_complaints(db: AsyncSession) -> int | None:
    value: int | None = await db.scalar(select(func.count()).select_from(Complaint).where(Complaint.status == "open"))
    return value


async def oldest_open_complaint_at(db: AsyncSession) -> datetime | None:
    value: datetime | None = await db.scalar(select(func.min(Complaint.created_at)).where(Complaint.status == "open"))
    return value
