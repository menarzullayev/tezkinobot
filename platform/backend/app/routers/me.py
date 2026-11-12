"""EP-2 — /api/me: authenticated user state (favorites + resume), cross-device.

Identity is the VERIFIED Telegram Mini-App initData `telegram_id` (never a client-supplied id; ADR-011 §4).
A plain browser (no/invalid initData) gets 401 → the SPA keeps its client-side (localStorage) lists. Backed by
the canonical core `Favorite`/`ResumePosition` (ADR-004 seam) over the SEPARATE core store, so favorites and
resume follow the user across web / bot / Mini-App instead of living per-device.
"""

from core.db.models.media import MediaContent
from core.schemas.content import MediaContentRead
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field, StrictStr, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from ..appearance import LAYOUTS, SKINS, get_appearance, set_appearance
from ..config import get_settings
from ..core_favorites import add_favorite, list_favorites, remove_favorite
from ..core_identity import upsert_core_user
from ..core_resume import list_resume, upsert_resume
from ..core_store import get_core_db
from ..database import get_db
from ..notifications import (
    add_follow,
    get_prefs,
    list_follows,
    remove_follow,
    set_prefs,
)
from ..webapp_auth import verify_init_data

router = APIRouter(prefix="/api/me", tags=["Me"])
settings = get_settings()


async def require_viewer(x_telegram_init_data: str | None = Header(None)) -> int:
    """Verified `telegram_id` from the Mini-App initData, else 401. The ONLY trusted identity source (ADR-011 §4):
    the id is extracted from Telegram's HMAC-signed initData; a raw client-supplied id is never trusted."""
    tid = (
        verify_init_data(x_telegram_init_data, settings.telegram_bot_token, settings.webapp_initdata_max_age_seconds)
        if x_telegram_init_data
        else None
    )
    if tid is None:
        raise HTTPException(status_code=401, detail={"error": "auth_required"})
    return tid


class FavoriteBody(BaseModel):
    content_id: int = Field(..., ge=1)


class ResumeBody(BaseModel):
    position_seconds: int = Field(..., ge=0)
    duration_seconds: int | None = Field(default=None, ge=0)


def _item(mc: MediaContent) -> dict:
    """Serialize a core MediaContent into the same shape the SPA's catalog item uses (poster/genre/etc)."""
    return MediaContentRead.model_validate(mc).model_dump()


async def _require_content(core_db: AsyncSession, content_id: int) -> MediaContent:
    mc = await core_db.get(MediaContent, content_id)
    if mc is None:
        raise HTTPException(status_code=404, detail={"error": "content_not_found"})
    return mc


# --------------------------------------------------------------------------- favorites


@router.get("/favorites")
async def get_favorites(viewer: int = Depends(require_viewer), core_db: AsyncSession = Depends(get_core_db)):
    rows = await list_favorites(core_db, viewer)
    return {"items": [_item(f.mediacontent) for f in rows if f.mediacontent is not None]}


@router.post("/favorites")
async def post_favorite(
    body: FavoriteBody, viewer: int = Depends(require_viewer), core_db: AsyncSession = Depends(get_core_db)
):
    await _require_content(core_db, body.content_id)
    await upsert_core_user(core_db, viewer)  # FK: favorites.user_telegram_id → users.telegram_id
    await add_favorite(core_db, viewer, body.content_id)
    await core_db.commit()
    return {"status": "ok"}


@router.delete("/favorites/{content_id}")
async def delete_favorite(
    content_id: int, viewer: int = Depends(require_viewer), core_db: AsyncSession = Depends(get_core_db)
):
    removed = await remove_favorite(core_db, viewer, content_id)
    await core_db.commit()
    return {"status": "ok", "removed": removed}


# --------------------------------------------------------------------------- resume


@router.get("/resume")
async def get_resume_list(viewer: int = Depends(require_viewer), core_db: AsyncSession = Depends(get_core_db)):
    rows = await list_resume(core_db, viewer)
    return {
        "items": [
            {
                **_item(r.mediacontent),
                "position_seconds": r.position_seconds,
                "duration_seconds": r.duration_seconds,
            }
            for r in rows
            if r.mediacontent is not None
        ]
    }


@router.put("/resume/{content_id}")
async def put_resume(
    content_id: int,
    body: ResumeBody,
    viewer: int = Depends(require_viewer),
    core_db: AsyncSession = Depends(get_core_db),
):
    await _require_content(core_db, content_id)
    await upsert_core_user(core_db, viewer)  # FK: resume.user_telegram_id → users.telegram_id
    await upsert_resume(
        core_db,
        viewer,
        content_id,
        body.position_seconds,
        duration_seconds=body.duration_seconds,
    )
    await core_db.commit()
    return {"status": "ok"}


# --------------------------------------------------------------------------- notifications (EP-4, platform store)


class PrefsBody(BaseModel):
    new_content: bool | None = None
    new_episode: bool | None = None
    reminders: bool | None = None
    promos: bool | None = None


class FollowBody(BaseModel):
    numeric_id: int = Field(..., ge=1)


@router.get("/notifications")
async def get_notification_prefs(viewer: int = Depends(require_viewer), db: AsyncSession = Depends(get_db)):
    return await get_prefs(db, viewer)


@router.put("/notifications")
async def put_notification_prefs(
    body: PrefsBody, viewer: int = Depends(require_viewer), db: AsyncSession = Depends(get_db)
):
    flags = {k: v for k, v in body.model_dump().items() if v is not None}
    prefs = await set_prefs(db, viewer, **flags)
    await db.commit()
    return prefs


@router.get("/follows")
async def get_follows(viewer: int = Depends(require_viewer), db: AsyncSession = Depends(get_db)):
    return {"numeric_ids": await list_follows(db, viewer)}


@router.post("/follows")
async def post_follow(body: FollowBody, viewer: int = Depends(require_viewer), db: AsyncSession = Depends(get_db)):
    await add_follow(db, viewer, body.numeric_id)
    await db.commit()
    return {"status": "ok"}


@router.delete("/follows/{numeric_id}")
async def delete_follow(numeric_id: int, viewer: int = Depends(require_viewer), db: AsyncSession = Depends(get_db)):
    await remove_follow(db, viewer, numeric_id)
    await db.commit()
    return {"status": "ok"}


# --------------------------------------------------------------------------- appearance (layout + skin)


class AppearanceBody(BaseModel):
    layout: StrictStr
    skin: StrictStr

    @field_validator("layout")
    @classmethod
    def _layout_allowed(cls, v: str) -> str:
        if v not in LAYOUTS:
            raise ValueError(f"layout must be one of {', '.join(LAYOUTS)}")
        return v

    @field_validator("skin")
    @classmethod
    def _skin_allowed(cls, v: str) -> str:
        if v not in SKINS:
            raise ValueError(f"skin must be one of {', '.join(SKINS)}")
        return v


@router.get("/appearance")
async def get_viewer_appearance(viewer: int = Depends(require_viewer), db: AsyncSession = Depends(get_db)):
    return await get_appearance(db, viewer)


@router.put("/appearance")
async def put_viewer_appearance(
    body: AppearanceBody, viewer: int = Depends(require_viewer), db: AsyncSession = Depends(get_db)
):
    result = await set_appearance(db, viewer, body.layout, body.skin)
    await db.commit()
    return result
