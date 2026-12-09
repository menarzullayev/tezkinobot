"""Engagement queries — votes + comments (core store; no platform imports)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.db.models.engagement import CommentReport, ContentComment, ContentVote
from core.db.models.user import User

VoteValue = Literal["like", "dislike"]
REPORT_HIDE_THRESHOLD = 3
COMMENT_RATE_WINDOW = timedelta(minutes=10)
COMMENT_RATE_MAX = 5


async def vote_counts(session: AsyncSession, content_id: int) -> tuple[int, int]:
    rows = (
        await session.execute(
            select(ContentVote.value, func.count())
            .where(ContentVote.mediacontent_id == content_id)
            .group_by(ContentVote.value)
        )
    ).all()
    likes = dislikes = 0
    for value, n in rows:
        if value == "like":
            likes = int(n)
        elif value == "dislike":
            dislikes = int(n)
    return likes, dislikes


async def get_user_vote(session: AsyncSession, content_id: int, user_id: int) -> str | None:
    row = await session.scalar(
        select(ContentVote.value).where(
            ContentVote.mediacontent_id == content_id,
            ContentVote.user_telegram_id == user_id,
        )
    )
    return row


async def comments_count(session: AsyncSession, content_id: int) -> int:
    n = await session.scalar(
        select(func.count())
        .select_from(ContentComment)
        .where(
            ContentComment.mediacontent_id == content_id,
            ContentComment.status == "visible",
        )
    )
    return int(n or 0)


async def engagement_summary(
    session: AsyncSession,
    content_id: int,
    viewer_id: int | None = None,
) -> dict[str, Any]:
    likes, dislikes = await vote_counts(session, content_id)
    count = await comments_count(session, content_id)
    my_vote = await get_user_vote(session, content_id, viewer_id) if viewer_id else None
    return {
        "likes": likes,
        "dislikes": dislikes,
        "comments_count": count,
        "my_vote": my_vote,
    }


async def upsert_vote(
    session: AsyncSession,
    *,
    content_id: int,
    user_id: int,
    value: VoteValue | None,
) -> str | None:
    """Set vote to like/dislike, or clear when value is None. Returns current my_vote."""
    existing = await session.scalar(
        select(ContentVote).where(
            ContentVote.mediacontent_id == content_id,
            ContentVote.user_telegram_id == user_id,
        )
    )
    if value is None:
        if existing is not None:
            await session.delete(existing)
            await session.flush()
        return None
    if existing is None:
        session.add(
            ContentVote(
                user_telegram_id=user_id,
                mediacontent_id=content_id,
                value=value,
                created_by=user_id,
                updated_by=user_id,
            )
        )
    else:
        existing.value = value
        existing.updated_by = user_id
    await session.flush()
    return value


async def list_comments(
    session: AsyncSession,
    content_id: int,
    *,
    limit: int = 20,
    offset: int = 0,
) -> list[ContentComment]:
    result = await session.execute(
        select(ContentComment)
        .options(selectinload(ContentComment.user))
        .where(
            ContentComment.mediacontent_id == content_id,
            ContentComment.status == "visible",
        )
        .order_by(ContentComment.created_at.desc())
        .limit(limit + 1)
        .offset(offset)
    )
    return list(result.scalars().all())


async def recent_comment_count(session: AsyncSession, user_id: int) -> int:
    since = datetime.now(UTC) - COMMENT_RATE_WINDOW
    n = await session.scalar(
        select(func.count())
        .select_from(ContentComment)
        .where(
            ContentComment.user_telegram_id == user_id,
            ContentComment.created_at >= since,
        )
    )
    return int(n or 0)


async def add_comment(
    session: AsyncSession,
    *,
    content_id: int,
    user_id: int,
    body: str,
) -> ContentComment:
    row = ContentComment(
        user_telegram_id=user_id,
        mediacontent_id=content_id,
        body=body,
        status="visible",
        report_count=0,
        created_by=user_id,
        updated_by=user_id,
    )
    session.add(row)
    await session.flush()
    await session.refresh(row)
    user = await session.get(User, user_id)
    if user is not None:
        row.user = user
    return row


async def hide_own_comment(session: AsyncSession, comment_id: int, user_id: int) -> bool:
    row = await session.get(ContentComment, comment_id)
    if row is None or row.user_telegram_id != user_id:
        return False
    if row.status == "hidden":
        return True
    row.status = "hidden"
    row.updated_by = user_id
    await session.flush()
    return True


async def report_comment(
    session: AsyncSession, comment_id: int, user_id: int
) -> ContentComment | None:
    row = await session.get(ContentComment, comment_id)
    if row is None or row.status != "visible":
        return None
    if row.user_telegram_id == user_id:
        return row  # cannot report own; no-op return
    existing = await session.scalar(
        select(CommentReport).where(
            CommentReport.comment_id == comment_id,
            CommentReport.user_telegram_id == user_id,
        )
    )
    if existing is not None:
        return row
    session.add(
        CommentReport(
            user_telegram_id=user_id,
            comment_id=comment_id,
            created_by=user_id,
            updated_by=user_id,
        )
    )
    row.report_count = int(row.report_count or 0) + 1
    if row.report_count >= REPORT_HIDE_THRESHOLD:
        row.status = "hidden"
    row.updated_by = user_id
    await session.flush()
    return row
