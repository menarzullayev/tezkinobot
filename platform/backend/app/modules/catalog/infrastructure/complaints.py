"""Complaint queries of the admin review API. Same statements, same order as the former route.

Functions run on the caller's session and never commit: the route owns the commit points.
"""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.infrastructure.models import Complaint


async def complaint_list_rows(
    db: AsyncSession, *, status: str | None, limit: int, offset: int
) -> list[tuple[Complaint, int]]:
    """Complaints newest first with the count of complaints that share the film's numeric_id (one round trip)."""
    sibling = aliased(Complaint)
    film_complaint_count = (
        select(func.count(sibling.id))
        .where(sibling.numeric_id == Complaint.numeric_id)
        .correlate(Complaint)
        .scalar_subquery()
    )
    stmt = select(Complaint, film_complaint_count.label("film_complaint_count"))
    if status is not None:
        stmt = stmt.where(Complaint.status == status)
    # id desc as a stable tiebreaker so equal created_at instants (fast test inserts) still page deterministically.
    stmt = stmt.order_by(Complaint.created_at.desc(), Complaint.id.desc()).limit(limit).offset(offset)
    rows = (await db.execute(stmt)).all()
    return [(c, count) for c, count in rows]


async def complaint_by_id(db: AsyncSession, complaint_id: int) -> Complaint | None:
    return await db.get(Complaint, complaint_id)
