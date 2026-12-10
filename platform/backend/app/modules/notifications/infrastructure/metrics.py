"""Admin metrics over the notification queue (notification_jobs). Same statements as the former admin section."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models import NotificationJob


async def job_counts_by_status(db: AsyncSession) -> list[tuple[str, int]]:
    rows = (await db.execute(select(NotificationJob.status, func.count()).group_by(NotificationJob.status))).all()
    return [(status, cnt) for status, cnt in rows]


async def newest_failed_job_error(db: AsyncSession) -> str | None:
    value: str | None = await db.scalar(
        select(NotificationJob.error)
        .where(NotificationJob.status == "failed")
        .order_by(NotificationJob.id.desc())
        .limit(1)
    )
    return value
