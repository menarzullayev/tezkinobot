"""Resolve reel codes to films, and read a film's codes (ADR-024).

The forward direction (code → film + platform) is the funnel's entry: a viewer types a number, the bot must
learn WHICH film and WHICH platform. The reverse direction (film → its codes) drives the app display and the
admin panel. Both go through the ``content_codes`` table, keeping ``MediaContent`` free of code columns.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.db.models.codes import CodePlatform, ContentCode
from core.db.models.media import MediaContent


async def resolve_code(db: AsyncSession, code: str) -> tuple[MediaContent, CodePlatform] | None:
    """A typed code → (film, platform), or None. The single global lookup the reel funnel hangs on.

    Matched exactly as typed (after trim): codes are canonical strings with no leading zeros, so there is no
    normalization to get wrong. The global UNIQUE(code) means at most one row can match.
    """
    normalized = (code or "").strip()
    if not normalized:
        return None
    row = (
        await db.execute(select(ContentCode).where(ContentCode.code == normalized))
    ).scalar_one_or_none()
    if row is None:
        return None
    content = (
        await db.execute(select(MediaContent).where(MediaContent.id == row.content_id))
    ).scalar_one_or_none()
    if content is None:
        return None  # dangling code (film deleted without CASCADE running) — treat as not found
    platform = next((p for p in CodePlatform if p.value == row.platform), CodePlatform.DIRECT)
    return content, platform


async def codes_for_content(db: AsyncSession, content_id: int) -> list[ContentCode]:
    """Every code for a film — auto and custom, all platforms. For the admin panel and the app."""
    stmt = (
        select(ContentCode)
        .where(ContentCode.content_id == content_id)
        .order_by(ContentCode.is_custom, ContentCode.id)
    )
    return list((await db.execute(stmt)).scalars().all())


async def direct_code(db: AsyncSession, content_id: int) -> str | None:
    """The film's canonical DIRECT auto code — what the app shows and non-attribution links use (ADR-024 #8)."""
    stmt = select(ContentCode.code).where(
        ContentCode.content_id == content_id,
        ContentCode.platform == CodePlatform.DIRECT,
        ContentCode.is_custom.is_(False),
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def platform_code_map(db: AsyncSession, content_id: int) -> dict[str, str]:
    """platform → auto code for a film. Admin-facing (which number is printed where)."""
    stmt = select(ContentCode.platform, ContentCode.code).where(
        ContentCode.content_id == content_id,
        ContentCode.is_custom.is_(False),
    )
    return {str(platform): code for platform, code in (await db.execute(stmt)).all()}
