"""Catalog + Search API — read-only over the transport-independent core (ADR-006 Catalog module).

Reads `MediaContent` (film/serial/multfilm) from the SEPARATE core store via the core query layer. No business
logic here — pure delivery over `core.db.queries` (ADR-006: modules consume core; core never imports platform).
**PUBLIC** (unauthenticated, published-only) — this is the public cinema surface (ADR-009). Watch/stream is
separately ticket-gated (public_stream HMAC); admin write is ADMIN_TOKEN-gated.
"""

import json
import re

from collections.abc import Sequence

from core.db.models.enums import MediaContentType
from core.db.models.media import MediaContent, MediaFile
from core.db.queries.code_queries import direct_code as _direct_code
from core.db.queries.engagement_queries import comments_count, vote_counts
from core.db.queries.media_file_queries import get_media_files_for_content
from core.db.queries.media_queries import (
    get_all_media_content,
    get_media_content_by_id,
    get_media_content_by_numeric_id,
    get_random_media_content,
    search_media_content_by_title,
)
from core.schemas.content import EpisodeRead, MediaContentDetail, MediaContentRead, MediaFileRead
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.core_store import get_core_db
from app.infrastructure.database import get_db
from app.modules.access_entitlement.infrastructure.public_titles import get_watchable_public_title

router = APIRouter(prefix="/catalog", tags=["Catalog"])


class CatalogPage(BaseModel):
    """One page of catalog items. `has_more` avoids an extra COUNT query (fetch limit+1, trim)."""

    items: list[MediaContentRead]
    limit: int
    offset: int
    has_more: bool


class CatalogDetail(MediaContentDetail):
    """Platform detail response = core catalog fields + the streaming bridge (ADR-012 A1).

    `is_watchable`/`watch_id` are resolved by a platform-store lookup and are NOT part of the core
    `MediaContentDetail` schema — core stays streaming-agnostic (ADR-003). A film is watchable when a platform
    `PublicTitle` exists whose `tezkino_id == content.custom_code` and carries a valid streamable source (ADR-013
    hybrid serving: a telegram `channel_message_id` OR a proxy `stream_url`); `watch_id` is that `tezkino_id` —
    the id the client passes to `POST /v1/ticket`.

    `source_type` (ADR-013) is surfaced as harmless, future-proof metadata (`telegram` | `proxy`; `youtube_embed`
    reserved for Phase 3) so the client can eventually pick a player mode. The proxy `stream_url` itself is NEVER
    exposed here — it resolves server-side after the ticket gate.
    """

    is_watchable: bool = False
    watch_id: str | None = None
    source_type: str | None = None
    # ADR-024 #8: the film's canonical DIRECT reel code — what the app shows as "Kod:" and builds the bot
    # deep link from. The per-platform codes are for reels; this is the one shown in-app. None until backfilled.
    direct_code: str | None = None
    # ADR-013 Faza 1b: the proxy variant quality labels available for this title (e.g. ["1080p","720p","480p"],
    # highest first) so the player can render a selector. Display metadata only — the variant URLs stay
    # server-side (resolved after the ticket gate). None for telegram-sourced or un-backfilled titles.
    available_qualities: list[str] | None = None
    # Tezkino-native engagement (separate from crawl properties.likes/dislikes).
    tezkino_likes: int = 0
    tezkino_dislikes: int = 0
    comments_count: int = 0


# Same token rule as `/v1/play` — crawl junk (`src1`) must not appear in the cinema quality menu.
_QUALITY_LABEL_RE = re.compile(r"^\d{3,4}p(?:-\d+)*$")


def _variant_labels(stream_variants_json: str | None) -> list[str] | None:
    """Parse a PublicTitle.stream_variants JSON map into quality labels, highest-first. None if empty/invalid.

    Labels whose URLs are on the known-dead proxy host denylist are omitted so the player does not
    offer qualities that cannot resolve. Non-quality keys (`src1`, …) are dropped too.
    """
    if not stream_variants_json:
        return None
    try:
        parsed = json.loads(stream_variants_json)
    except ValueError, TypeError:
        return None
    if not isinstance(parsed, dict) or not parsed:
        return None

    from app.infrastructure.dead_proxy_hosts import filter_live_stream_map

    live = filter_live_stream_map({str(k): v for k, v in parsed.items() if isinstance(v, str) and v})
    live = {k: v for k, v in live.items() if _QUALITY_LABEL_RE.match(k)}
    if not live:
        return None

    def _num(label: str) -> int:
        m = re.match(r"(\d+)", str(label))
        return int(m.group(1)) if m else -1

    return sorted(live.keys(), key=_num, reverse=True)


def _parse_content_type(value: str | None) -> MediaContentType | None:
    if value is None:
        return None
    ct = MediaContentType.from_value(value)
    if ct is None:
        raise HTTPException(status_code=400, detail=f"Invalid content_type: {value!r}")
    if ct is MediaContentType.MEDIACONTENT:
        # the polymorphic base identity is not a browseable concrete type
        raise HTTPException(status_code=400, detail="content_type must be movie | series | cartoon")
    return ct


def _page(rows: Sequence[MediaContent], limit: int, offset: int) -> CatalogPage:
    has_more = len(rows) > limit
    items = [MediaContentRead.model_validate(x) for x in rows[:limit]]
    return CatalogPage(items=items, limit=limit, offset=offset, has_more=has_more)


def _detail(
    content: MediaContent,
    files: list[MediaFile],
    *,
    is_watchable: bool = False,
    watch_id: str | None = None,
    source_type: str | None = None,
    available_qualities: list[str] | None = None,
    direct_code: str | None = None,
    tezkino_likes: int = 0,
    tezkino_dislikes: int = 0,
    comments_count: int = 0,
) -> CatalogDetail:
    base = MediaContentRead.model_validate(content).model_dump()
    return CatalogDetail(
        **base,
        episodes=[EpisodeRead.model_validate(e) for e in content.episodes],
        media_files=[MediaFileRead.model_validate(f) for f in files],
        is_watchable=is_watchable,
        watch_id=watch_id,
        source_type=source_type,
        available_qualities=available_qualities,
        direct_code=direct_code,
        tezkino_likes=tezkino_likes,
        tezkino_dislikes=tezkino_dislikes,
        comments_count=comments_count,
    )


async def _engagement_counts(core_db: AsyncSession, content_id: int) -> tuple[int, int, int]:
    likes, dislikes = await vote_counts(core_db, content_id)
    n = await comments_count(core_db, content_id)
    return likes, dislikes, n


async def _resolve_watch(
    db: AsyncSession, custom_code: str | None
) -> tuple[bool, str | None, str | None, list[str] | None]:
    """ADR-012 A1 bridge: resolve (`is_watchable`, `watch_id`, `source_type`) for a catalog film via one
    platform-store lookup.

    Watchable when a `PublicTitle(tezkino_id == custom_code)` exists with a valid streamable source (ADR-013:
    telegram `channel_message_id` OR proxy `stream_url`). No `custom_code` → never watchable. `source_type` is
    that row's source discriminator (None when not watchable). One lookup per detail call.
    """
    if not custom_code:
        return False, None, None, None
    title = await get_watchable_public_title(db, custom_code)
    if title is None:
        return False, None, None, None
    qualities = _variant_labels(getattr(title, "stream_variants", None))
    return True, title.tezkino_id, title.source_type, qualities


@router.get("", response_model=CatalogPage)
async def browse_catalog(
    content_type: str | None = Query(None, description="movie | series | cartoon"),
    genre: str | None = Query(None),
    release_year: int | None = Query(None),
    country: str | None = Query(None),
    language: str | None = Query(None, description="Exact language filter, e.g. uzbek | russian | english"),
    min_rating: float | None = Query(None, ge=0, le=10),
    sort_by: str | None = Query(None, pattern="^(rating|views_count|created_at|release_year)$"),
    sort_order: str = Query("desc", pattern="^(asc|desc)$"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0, le=100_000),
    core_db: AsyncSession = Depends(get_core_db),
) -> CatalogPage:
    """Browse the catalog with filters, sort and pagination."""
    ct = _parse_content_type(content_type)
    rows = await get_all_media_content(
        core_db,
        content_type=ct,
        min_rating=min_rating,
        genre=genre,
        release_year=release_year,
        country=country,
        language=language,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit + 1,
        offset=offset,
    )
    return _page(rows, limit, offset)


@router.get("/search", response_model=CatalogPage)
async def search_catalog(
    q: str = Query(..., min_length=1, max_length=200),
    content_type: str | None = Query(None, description="movie | series | cartoon"),
    genre: str | None = Query(None),
    release_year: int | None = Query(None),
    country: str | None = Query(None),
    language: str | None = Query(None, description="Exact language filter"),
    min_rating: float | None = Query(None, ge=0, le=10),
    sort_by: str | None = Query(None, pattern="^(rating|views_count|created_at|release_year)$"),
    sort_order: str = Query("desc", pattern="^(asc|desc)$"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0, le=100_000),
    core_db: AsyncSession = Depends(get_core_db),
) -> CatalogPage:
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
        language=language,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit + 1,
        offset=offset,
    )
    return _page(rows, limit, offset)


@router.get("/random", response_model=MediaContentRead)
async def random_content(
    core_db: AsyncSession = Depends(get_core_db),
) -> MediaContentRead:
    """A random catalog item (discover)."""
    content = await get_random_media_content(core_db)
    if not content:
        raise HTTPException(status_code=404, detail="Catalog is empty")
    return MediaContentRead.model_validate(content)


@router.get("/code/{numeric_id}", response_model=CatalogDetail)
async def get_by_code(
    numeric_id: int,
    core_db: AsyncSession = Depends(get_core_db),
    db: AsyncSession = Depends(get_db),
) -> CatalogDetail:
    """Find content by its numeric code (poster-scan flow), with full detail + streaming bridge (ADR-012 A1)."""
    content = await get_media_content_by_numeric_id(core_db, numeric_id)
    if not content:
        raise HTTPException(status_code=404, detail="Content not found")
    full = await get_media_content_by_id(core_db, content.id)  # polymorphic + episodes loaded
    if full is None:  # deleted between the two reads
        raise HTTPException(status_code=404, detail="Content not found")
    files = await get_media_files_for_content(core_db, content.id)
    is_watchable, watch_id, source_type, qualities = await _resolve_watch(db, full.custom_code)
    likes, dislikes, ccount = await _engagement_counts(core_db, full.id)
    return _detail(
        full,
        files,
        is_watchable=is_watchable,
        watch_id=watch_id,
        source_type=source_type,
        available_qualities=qualities,
        direct_code=await _direct_code(core_db, full.id),
        tezkino_likes=likes,
        tezkino_dislikes=dislikes,
        comments_count=ccount,
    )


@router.get("/{content_id}", response_model=CatalogDetail)
async def get_content_detail(
    content_id: int,
    core_db: AsyncSession = Depends(get_core_db),
    db: AsyncSession = Depends(get_db),
) -> CatalogDetail:
    """Full content detail — episodes + media files (metadata) + streaming bridge (ADR-012 A1)."""
    content = await get_media_content_by_id(core_db, content_id)
    if not content:
        raise HTTPException(status_code=404, detail="Content not found")
    files = await get_media_files_for_content(core_db, content_id)
    is_watchable, watch_id, source_type, qualities = await _resolve_watch(db, content.custom_code)
    likes, dislikes, ccount = await _engagement_counts(core_db, content.id)
    return _detail(
        content,
        files,
        direct_code=await _direct_code(core_db, content.id),
        is_watchable=is_watchable,
        watch_id=watch_id,
        source_type=source_type,
        available_qualities=qualities,
        tezkino_likes=likes,
        tezkino_dislikes=dislikes,
        comments_count=ccount,
    )
