"""Admin Panel — catalog content management API (ADR-008).

Thin admin-gated delivery over the core admin write layer (core.db.queries.admin_queries) + the core store.
No business logic here (ADR-006). Every route requires the ADMIN_TOKEN bearer (require_admin, fail-closed).
Admin sees unpublished drafts (include_unpublished) — unlike the public /api/catalog.
"""

import logging

from core.db.models.enums import MediaContentType
from core.db.queries.admin_queries import create_content, delete_content, set_published, update_content
from core.db.queries.media_queries import get_all_media_content
from core.schemas.content import MediaContentCreate, MediaContentRead, MediaContentUpdate
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.presentation.api.deps.admin_auth import require_admin
from app.infrastructure.core_store import get_core_db
from app.infrastructure.database import get_db
from app.modules.notifications.infrastructure.jobs import enqueue_job

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin/catalog", tags=["Admin"], dependencies=[Depends(require_admin)])


def _parse_ct(value: str) -> MediaContentType:
    ct = MediaContentType.from_value(value)
    if ct is None or ct is MediaContentType.MEDIACONTENT:
        raise HTTPException(status_code=400, detail="content_type must be movie | series | cartoon")
    return ct


@router.get("", response_model=list[MediaContentRead])
async def admin_list(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0, le=100_000),
    core_db: AsyncSession = Depends(get_core_db),
) -> list[MediaContentRead]:
    """List ALL content including unpublished drafts (admin view)."""
    rows = await get_all_media_content(core_db, include_unpublished=True, limit=limit, offset=offset)
    return [MediaContentRead.model_validate(r) for r in rows]


@router.post("", response_model=MediaContentRead, status_code=201)
async def admin_create(payload: MediaContentCreate, core_db: AsyncSession = Depends(get_core_db)) -> MediaContentRead:
    """Create catalog content (movie/series/cartoon)."""
    ct = _parse_ct(payload.content_type)
    fields = payload.model_dump(exclude={"content_type"})
    try:
        obj = await create_content(core_db, ct, fields)
        await core_db.commit()
    except IntegrityError:
        await core_db.rollback()
        raise HTTPException(status_code=409, detail="numeric_id or custom_code already exists")
    except DataError:
        await core_db.rollback()
        raise HTTPException(status_code=400, detail="Invalid field value")
    await core_db.refresh(obj)
    return MediaContentRead.model_validate(obj)


@router.patch("/{content_id}", response_model=MediaContentRead)
async def admin_update(
    content_id: int, payload: MediaContentUpdate, core_db: AsyncSession = Depends(get_core_db)
) -> MediaContentRead:
    """Update content fields (only fields provided in the body change)."""
    obj = await update_content(core_db, content_id, payload.model_dump(exclude_unset=True))
    if obj is None:
        raise HTTPException(status_code=404, detail="Content not found")
    try:
        await core_db.commit()
    except IntegrityError:
        await core_db.rollback()
        raise HTTPException(status_code=409, detail="custom_code already exists")
    except DataError:
        await core_db.rollback()
        raise HTTPException(status_code=400, detail="Invalid field value")
    await core_db.refresh(obj)
    return MediaContentRead.model_validate(obj)


@router.post("/{content_id}/publish", response_model=MediaContentRead)
async def admin_set_published(
    content_id: int,
    published: bool = Query(True),
    notify: bool = Query(True, description="On publish, notify new-content subscribers (deduped)."),
    core_db: AsyncSession = Depends(get_core_db),
    db: AsyncSession = Depends(get_db),
) -> MediaContentRead:
    """Publish (default) or unpublish content. On publish, ENQUEUES the EP-4 new-content notification onto the
    durable job queue (drained restart-safely; deduped per title, so re-publishing never re-spams; pass
    notify=false for silent/bulk publishes)."""
    obj = await set_published(core_db, content_id, published)
    if obj is None:
        raise HTTPException(status_code=404, detail="Content not found")
    await core_db.commit()
    await core_db.refresh(obj)
    dto = MediaContentRead.model_validate(obj)

    if published and notify:
        try:  # best-effort — a queue hiccup must never fail the publish (the content is already published)
            await enqueue_job(
                db,
                "new_content",
                {
                    "title": dto.title,
                    "numeric_id": dto.numeric_id,
                    "custom_code": dto.custom_code,
                    "content_type": dto.content_type,
                },
            )
        except Exception as exc:
            logger.warning("publish-hook enqueue failed for content %s: %s", content_id, exc)

    return dto


@router.delete("/{content_id}", status_code=204, response_model=None)
async def admin_delete(content_id: int, core_db: AsyncSession = Depends(get_core_db)) -> None:
    """Delete content (cascades episodes + media files)."""
    ok = await delete_content(core_db, content_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Content not found")
    await core_db.commit()


# ─────────────────────────────── ADR-024 codes ───────────────────────────────


class CustomCodeCreate(BaseModel):
    """A vanity code to attach to a film (TITANIK, TIK-TITANIK). Must carry a non-digit (ADR-024 #7)."""

    code: str = Field(..., min_length=1, max_length=64)
    platform: str = "direct"


class CodeRow(BaseModel):
    code: str
    platform: str
    is_custom: bool


@router.get("/{content_id}/codes", response_model=list[CodeRow])
async def admin_list_codes(content_id: int, core_db: AsyncSession = Depends(get_core_db)) -> list[CodeRow]:
    """Every reel code for a film — the six auto codes plus any custom ones (ADR-024)."""
    from core.db.queries.code_queries import codes_for_content

    rows = await codes_for_content(core_db, content_id)
    return [CodeRow(code=r.code, platform=r.platform, is_custom=r.is_custom) for r in rows]


@router.post("/{content_id}/codes", response_model=CodeRow, status_code=201)
async def admin_add_custom_code(
    content_id: int, payload: CustomCodeCreate, core_db: AsyncSession = Depends(get_core_db)
) -> CodeRow:
    """Attach a custom vanity code (ADR-024 #7). 422 if it has no non-digit; 409 if the code is already taken.

    The global UNIQUE spans auto AND custom, so a vanity code can never shadow a real minted number — a taken
    code (whatever film it belongs to) is rejected here rather than silently overwriting.
    """
    from core.db.models.codes import CodePlatform
    from core.services.code_mint import add_custom_code, is_valid_custom_code

    if not is_valid_custom_code(payload.code):
        raise HTTPException(status_code=422, detail="custom_code_needs_a_letter")
    platform = next((p for p in CodePlatform if p.value == payload.platform), CodePlatform.DIRECT)
    row = await add_custom_code(core_db, content_id, payload.code, platform)
    if row is None:
        raise HTTPException(status_code=409, detail="code_taken")
    await core_db.commit()
    return CodeRow(code=row.code, platform=row.platform, is_custom=row.is_custom)
