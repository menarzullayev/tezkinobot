"""Catalog + Search API — read-only over the transport-independent core (ADR-006 Catalog module).

Reads `MediaContent` (film/serial/multfilm) from the SEPARATE core store via the core query layer. No business
logic here — pure delivery over `core.db.queries` (ADR-006: modules consume core; core never imports platform).
**PUBLIC** (unauthenticated, published-only) — this is the public cinema surface (ADR-009). Watch/stream is
separately ticket-gated (public_stream HMAC); admin write is ADMIN_TOKEN-gated.
"""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from core.db.models.enums import MediaContentType
from core.db.queries.media_file_queries import get_media_files_for_content
from core.db.queries.media_queries import (
    get_all_media_content,
    get_media_content_by_id,
    get_media_content_by_numeric_id,
    get_random_media_content,
    search_media_content_by_title,
)
from core.schemas.content import EpisodeRead, MediaContentDetail, MediaContentRead, MediaFileRead

from ..core_store import get_core_db

router = APIRouter(prefix="/catalog", tags=["Catalog"])


class CatalogPage(BaseModel):
    """One page of catalog items. `has_more` avoids an extra COUNT query (fetch limit+1, trim)."""

    items: List[MediaContentRead]
    limit: int
    offset: int
    has_more: bool


def _parse_content_type(value: Optional[str]) -> Optional[MediaContentType]:
    if value is None:
        return None
    try:
        ct = MediaContentType(value)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid content_type: {value!r}")
    if ct is MediaContentType.MEDIACONTENT:
        # the polymorphic base identity is not a browseable concrete type
        raise HTTPException(status_code=400, detail="content_type must be movie | series | cartoon")
    return ct


def _page(rows, limit: int, offset: int) -> CatalogPage:
    has_more = len(rows) > limit
    items = [MediaContentRead.model_validate(x) for x in rows[:limit]]
    return CatalogPage(items=items, limit=limit, offset=offset, has_more=has_more)


def _detail(content, files) -> MediaContentDetail:
    base = MediaContentRead.model_validate(content).model_dump()
    return MediaContentDetail(
        **base,
        episodes=[EpisodeRead.model_validate(e) for e in content.episodes],
        media_files=[MediaFileRead.model_validate(f) for f in files],
    )


@router.get("", response_model=CatalogPage)
async def browse_catalog(
    content_type: Optional[str] = Query(None, description="movie | series | cartoon"),
    genre: Optional[str] = Query(None),
    release_year: Optional[int] = Query(None),
    country: Optional[str] = Query(None),
    min_rating: Optional[float] = Query(None, ge=0, le=10),
    sort_by: Optional[str] = Query(None, pattern="^(rating|views_count|created_at)$"),
    sort_order: str = Query("desc", pattern="^(asc|desc)$"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0, le=100_000),
    core_db: AsyncSession = Depends(get_core_db),
):
    """Browse the catalog with filters, sort and pagination."""
    ct = _parse_content_type(content_type)
    rows = await get_all_media_content(
        core_db,
        content_type=ct,
        min_rating=min_rating,
        genre=genre,
        release_year=release_year,
        country=country,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit + 1,
        offset=offset,
    )
    return _page(rows, limit, offset)


@router.get("/search", response_model=CatalogPage)
async def search_catalog(
    q: str = Query(..., min_length=1, max_length=200),
    content_type: Optional[str] = Query(None, description="movie | series | cartoon"),
    genre: Optional[str] = Query(None),
    release_year: Optional[int] = Query(None),
    country: Optional[str] = Query(None),
    min_rating: Optional[float] = Query(None, ge=0, le=10),
    sort_by: Optional[str] = Query(None, pattern="^(rating|views_count|created_at)$"),
    sort_order: str = Query("desc", pattern="^(asc|desc)$"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0, le=100_000),
    core_db: AsyncSession = Depends(get_core_db),
):
    """Search the catalog by title/description substring, with the same filters/sort as browse (ADR-007:
    consistent across dialects). Title-substring matches rank above description-only matches (relevance)."""
    ct = _parse_content_type(content_type)
    rows = await search_media_content_by_title(
        core_db,
        q,
        content_type=ct,
        min_rating=min_rating,
        genre=genre,
        release_year=release_year,
        country=country,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit + 1,
        offset=offset,
    )
    return _page(rows, limit, offset)


@router.get("/random", response_model=MediaContentRead)
async def random_content(
    core_db: AsyncSession = Depends(get_core_db),
):
    """A random catalog item (discover)."""
    content = await get_random_media_content(core_db)
    if not content:
        raise HTTPException(status_code=404, detail="Catalog is empty")
    return MediaContentRead.model_validate(content)


@router.get("/code/{numeric_id}", response_model=MediaContentDetail)
async def get_by_code(
    numeric_id: int,
    core_db: AsyncSession = Depends(get_core_db),
):
    """Find content by its numeric code (poster-scan flow), with full detail."""
    content = await get_media_content_by_numeric_id(core_db, numeric_id)
    if not content:
        raise HTTPException(status_code=404, detail="Content not found")
    full = await get_media_content_by_id(core_db, content.id)  # polymorphic + episodes loaded
    files = await get_media_files_for_content(core_db, content.id)
    return _detail(full, files)


@router.get("/{content_id}", response_model=MediaContentDetail)
async def get_content_detail(
    content_id: int,
    core_db: AsyncSession = Depends(get_core_db),
):
    """Full content detail — episodes (series/cartoon) + media files (watch sources)."""
    content = await get_media_content_by_id(core_db, content_id)
    if not content:
        raise HTTPException(status_code=404, detail="Content not found")
    files = await get_media_files_for_content(core_db, content_id)
    return _detail(content, files)
