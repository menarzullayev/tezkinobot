"""Tezkino-native likes/dislikes + comments (UGC). Catalog-scoped reads; /api/me writes."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from core.db.models.user import User as CoreUser
from core.db.queries.engagement_queries import (
    COMMENT_RATE_MAX,
    add_comment,
    engagement_summary,
    hide_own_comment,
    list_comments,
    recent_comment_count,
    report_comment,
    upsert_vote,
)
from core.db.queries.media_queries import get_media_content_by_id
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from slowapi import Limiter
from sqlalchemy.ext.asyncio import AsyncSession

from app.presentation.api.deps.client_ip import client_ip_key
from app.modules.identity_auth.infrastructure.core_identity import upsert_core_user
from app.modules.library.domain.comment_moderation import normalize_comment_body, validate_comment_body
from app.infrastructure.core_store import get_core_db
from app.infrastructure.database import get_db
from app.infrastructure.models import User
from app.presentation.api.deps.viewer_resolve import resolve_verified_telegram_id
from .me import require_viewer

limiter = Limiter(key_func=client_ip_key)

catalog_engagement_router = APIRouter(prefix="/catalog", tags=["Engagement"])
me_engagement_router = APIRouter(prefix="/api/me", tags=["Engagement"])


class EngagementOut(BaseModel):
    likes: int
    dislikes: int
    comments_count: int
    my_vote: Literal["like", "dislike"] | None = None


class VoteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vote: Literal["like", "dislike"] | None = None


class CommentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str = Field(..., min_length=1, max_length=800)


class CommentOut(BaseModel):
    id: int
    body: str
    author_name: str
    created_at: datetime
    is_mine: bool = False


class CommentPage(BaseModel):
    items: list[CommentOut]
    limit: int
    offset: int
    has_more: bool


def _author_name(user: CoreUser | User | None) -> str:
    if user is None:
        return "Foydalanuvchi"
    name = (getattr(user, "first_name", None) or "").strip()
    if not name:
        name = (getattr(user, "username", None) or "").strip()
    if name:
        return name[:40]
    tid = getattr(user, "telegram_id", None)
    return f"User …{str(tid)[-4:]}" if tid else "Foydalanuvchi"


async def _optional_viewer(
    request: Request,
    x_telegram_init_data: str | None = Header(None),
    db: AsyncSession = Depends(get_db),
) -> int | None:
    return await resolve_verified_telegram_id(request, x_telegram_init_data, db)


async def _require_content(core_db: AsyncSession, content_id: int) -> None:
    mc = await get_media_content_by_id(core_db, content_id)
    if mc is None or not mc.is_published:
        raise HTTPException(status_code=404, detail={"error": "content_not_found"})


@catalog_engagement_router.get("/{content_id}/engagement", response_model=EngagementOut)
async def get_engagement(
    content_id: int,
    core_db: AsyncSession = Depends(get_core_db),
    viewer: int | None = Depends(_optional_viewer),
) -> EngagementOut:
    await _require_content(core_db, content_id)
    data = await engagement_summary(core_db, content_id, viewer)
    return EngagementOut(**data)


@catalog_engagement_router.get("/{content_id}/comments", response_model=CommentPage)
async def get_comments(
    content_id: int,
    limit: int = Query(20, ge=1, le=50),
    offset: int = Query(0, ge=0, le=10_000),
    core_db: AsyncSession = Depends(get_core_db),
    viewer: int | None = Depends(_optional_viewer),
) -> CommentPage:
    await _require_content(core_db, content_id)
    rows = await list_comments(core_db, content_id, limit=limit, offset=offset)
    has_more = len(rows) > limit
    items = [
        CommentOut(
            id=r.id,
            body=r.body,
            author_name=_author_name(r.user),
            created_at=r.created_at if r.created_at.tzinfo else r.created_at.replace(tzinfo=UTC),
            is_mine=viewer is not None and r.user_telegram_id == viewer,
        )
        for r in rows[:limit]
    ]
    return CommentPage(items=items, limit=limit, offset=offset, has_more=has_more)


@catalog_engagement_router.post("/{content_id}/comments", response_model=CommentOut)
@limiter.limit("10/minute")
async def post_comment(
    request: Request,
    content_id: int,
    body: CommentCreate,
    viewer: int = Depends(require_viewer),
    core_db: AsyncSession = Depends(get_core_db),
) -> CommentOut:
    await _require_content(core_db, content_id)
    await upsert_core_user(core_db, viewer)
    err = validate_comment_body(body.body)
    if err:
        raise HTTPException(status_code=400, detail={"error": err})
    if await recent_comment_count(core_db, viewer) >= COMMENT_RATE_MAX:
        raise HTTPException(status_code=429, detail={"error": "rate_limited"})
    text = normalize_comment_body(body.body)
    row = await add_comment(core_db, content_id=content_id, user_id=viewer, body=text)
    await core_db.commit()
    return CommentOut(
        id=row.id,
        body=row.body,
        author_name=_author_name(row.user),
        created_at=row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=UTC),
        is_mine=True,
    )


@me_engagement_router.put("/votes/{content_id}", response_model=EngagementOut)
async def put_vote(
    content_id: int,
    body: VoteBody,
    viewer: int = Depends(require_viewer),
    core_db: AsyncSession = Depends(get_core_db),
) -> EngagementOut:
    await _require_content(core_db, content_id)
    await upsert_core_user(core_db, viewer)
    await upsert_vote(core_db, content_id=content_id, user_id=viewer, value=body.vote)
    await core_db.commit()
    data = await engagement_summary(core_db, content_id, viewer)
    return EngagementOut(**data)


@me_engagement_router.delete("/comments/{comment_id}", response_model=None)
async def delete_comment(
    comment_id: int,
    viewer: int = Depends(require_viewer),
    core_db: AsyncSession = Depends(get_core_db),
) -> dict[str, str]:
    ok = await hide_own_comment(core_db, comment_id, viewer)
    if not ok:
        raise HTTPException(status_code=404, detail={"error": "comment_not_found"})
    await core_db.commit()
    return {"status": "ok"}


@me_engagement_router.post("/comments/{comment_id}/report", response_model=None)
@limiter.limit("20/minute")
async def report_comment_endpoint(
    request: Request,
    comment_id: int,
    viewer: int = Depends(require_viewer),
    core_db: AsyncSession = Depends(get_core_db),
) -> dict[str, Any]:
    await upsert_core_user(core_db, viewer)
    row = await report_comment(core_db, comment_id, viewer)
    if row is None:
        raise HTTPException(status_code=404, detail={"error": "comment_not_found"})
    await core_db.commit()
    return {"status": "ok", "hidden": row.status == "hidden"}
