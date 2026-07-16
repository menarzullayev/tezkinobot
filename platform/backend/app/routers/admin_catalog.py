"""Admin Panel — catalog content management API (ADR-008).

Thin admin-gated delivery over the core admin write layer (core.db.queries.admin_queries) + the core store.
No business logic here (ADR-006). Every route requires the ADMIN_TOKEN bearer (require_admin, fail-closed).
Admin sees unpublished drafts (include_unpublished) — unlike the public /api/catalog.
"""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.db.models.enums import MediaContentType
from core.db.queries.admin_queries import create_content, delete_content, set_published, update_content
from core.db.queries.media_queries import get_all_media_content
from core.schemas.content import MediaContentCreate, MediaContentRead, MediaContentUpdate

from ..admin_auth import require_admin
from ..core_store import get_core_db

router = APIRouter(prefix="/admin/catalog", tags=["Admin"], dependencies=[Depends(require_admin)])


def _parse_ct(value: str) -> MediaContentType:
    try:
        ct = MediaContentType(value)
    except ValueError:
        raise HTTPException(status_code=400, detail="content_type must be movie | series | cartoon")
    if ct is MediaContentType.MEDIACONTENT:
        raise HTTPException(status_code=400, detail="content_type must be movie | series | cartoon")
    return ct


@router.get("", response_model=List[MediaContentRead])
async def admin_list(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0, le=100_000),
    core_db: AsyncSession = Depends(get_core_db),
):
    """List ALL content including unpublished drafts (admin view)."""
    rows = await get_all_media_content(core_db, include_unpublished=True, limit=limit, offset=offset)
    return [MediaContentRead.model_validate(r) for r in rows]


@router.post("", response_model=MediaContentRead, status_code=201)
async def admin_create(payload: MediaContentCreate, core_db: AsyncSession = Depends(get_core_db)):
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
async def admin_update(content_id: int, payload: MediaContentUpdate, core_db: AsyncSession = Depends(get_core_db)):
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
    core_db: AsyncSession = Depends(get_core_db),
):
    """Publish (default) or unpublish content."""
    obj = await set_published(core_db, content_id, published)
    if obj is None:
        raise HTTPException(status_code=404, detail="Content not found")
    await core_db.commit()
    await core_db.refresh(obj)
    return MediaContentRead.model_validate(obj)


@router.delete("/{content_id}", status_code=204)
async def admin_delete(content_id: int, core_db: AsyncSession = Depends(get_core_db)):
    """Delete content (cascades episodes + media files)."""
    ok = await delete_content(core_db, content_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Content not found")
    await core_db.commit()
