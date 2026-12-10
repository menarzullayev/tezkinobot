"""EP-2 — /api/me: authenticated user state (favorites + resume + profiles), cross-device.

Identity is a VERIFIED Telegram id from Mini-App initData OR the browser Login Widget session cookie
(ADR-011 §4 + ADR-025). A plain anonymous browser gets 401 → the SPA keeps client-side lists.
Favorites/resume are scoped to the active ViewerProfile.
"""

from typing import Any

from core.db.models.media import MediaContent
from core.schemas.content import MediaContentRead
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field, StrictStr, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity_auth.domain.appearance import LAYOUTS, SKINS
from app.modules.identity_auth.infrastructure.appearance import get_appearance, set_appearance
from app.config import get_settings
from app.modules.library.infrastructure.favorites import add_favorite, list_favorites, remove_favorite
from app.modules.identity_auth.infrastructure.core_identity import upsert_core_user
from app.modules.identity_auth.infrastructure.core_profiles import (
    activate_profile,
    create_profile,
    delete_profile,
    profiles_payload,
    resolve_active_profile_id,
    update_profile,
)
from app.modules.library.infrastructure.resume import list_resume, upsert_resume
from app.infrastructure.core_store import get_core_db
from app.infrastructure.database import get_db
from app.modules.notifications.infrastructure.service import (
    add_follow,
    get_prefs,
    list_follows,
    remove_follow,
    set_prefs,
)
from app.presentation.api.deps.viewer_resolve import resolve_verified_telegram_id

router = APIRouter(prefix="/api/me", tags=["Me"])
settings = get_settings()


async def require_viewer(
    request: Request,
    x_telegram_init_data: str | None = Header(None),
    db: AsyncSession = Depends(get_db),
) -> int:
    """Verified telegram_id from Mini-App initData or web session cookie, else 401."""
    tid = await resolve_verified_telegram_id(request, x_telegram_init_data, db)
    if tid is None:
        raise HTTPException(status_code=401, detail={"error": "auth_required"})
    return tid


class FavoriteBody(BaseModel):
    content_id: int = Field(..., ge=1)


class ResumeBody(BaseModel):
    position_seconds: int = Field(..., ge=0)
    duration_seconds: int | None = Field(default=None, ge=0)


class ProfileCreateBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    color: str | None = Field(default=None, max_length=16)
    is_kids: bool = False


class ProfilePatchBody(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    color: str | None = Field(default=None, max_length=16)
    is_kids: bool | None = None


def _item(mc: MediaContent) -> dict[str, Any]:
    """Serialize a core MediaContent into the same shape the SPA's catalog item uses (poster/genre/etc)."""
    return MediaContentRead.model_validate(mc).model_dump()


async def _require_content(core_db: AsyncSession, content_id: int) -> MediaContent:
    mc = await core_db.get(MediaContent, content_id)
    if mc is None:
        raise HTTPException(status_code=404, detail={"error": "content_not_found"})
    return mc


async def _active_profile(core_db: AsyncSession, viewer: int) -> int:
    await upsert_core_user(core_db, viewer)
    return await resolve_active_profile_id(core_db, viewer)


def _profile_error(exc: Exception) -> HTTPException:
    if isinstance(exc, LookupError):
        return HTTPException(status_code=404, detail={"error": "profile_not_found"})
    code = str(exc) if str(exc) else "profile_error"
    status = 409 if code in {"name_taken", "last_profile", "profile_limit"} else 400
    return HTTPException(status_code=status, detail={"error": code})


# --------------------------------------------------------------------------- profiles


@router.get("/profiles", response_model=None)
async def get_profiles(
    viewer: int = Depends(require_viewer), core_db: AsyncSession = Depends(get_core_db)
) -> dict[str, Any]:
    await upsert_core_user(core_db, viewer)
    payload = await profiles_payload(core_db, viewer)
    await core_db.commit()
    return payload


@router.post("/profiles", status_code=201, response_model=None)
async def post_profile(
    body: ProfileCreateBody,
    viewer: int = Depends(require_viewer),
    core_db: AsyncSession = Depends(get_core_db),
) -> dict[str, Any]:
    await upsert_core_user(core_db, viewer)
    try:
        profile = await create_profile(core_db, viewer, name=body.name, color=body.color, is_kids=body.is_kids)
    except (ValueError, LookupError) as exc:
        raise _profile_error(exc) from exc
    await core_db.commit()
    payload = await profiles_payload(core_db, viewer)
    await core_db.commit()
    return {"profile": next(i for i in payload["items"] if i["id"] == profile.id), **payload}


@router.patch("/profiles/{profile_id}", response_model=None)
async def patch_profile(
    profile_id: int,
    body: ProfilePatchBody,
    viewer: int = Depends(require_viewer),
    core_db: AsyncSession = Depends(get_core_db),
) -> dict[str, Any]:
    try:
        await update_profile(
            core_db,
            viewer,
            profile_id,
            name=body.name,
            color=body.color,
            is_kids=body.is_kids,
        )
    except (ValueError, LookupError) as exc:
        raise _profile_error(exc) from exc
    await core_db.commit()
    return await profiles_payload(core_db, viewer)


@router.delete("/profiles/{profile_id}", response_model=None)
async def remove_profile(
    profile_id: int,
    viewer: int = Depends(require_viewer),
    core_db: AsyncSession = Depends(get_core_db),
) -> dict[str, Any]:
    try:
        await delete_profile(core_db, viewer, profile_id)
    except (ValueError, LookupError) as exc:
        raise _profile_error(exc) from exc
    await core_db.commit()
    return await profiles_payload(core_db, viewer)


@router.post("/profiles/{profile_id}/activate", response_model=None)
async def post_activate_profile(
    profile_id: int,
    viewer: int = Depends(require_viewer),
    core_db: AsyncSession = Depends(get_core_db),
) -> dict[str, Any]:
    try:
        await activate_profile(core_db, viewer, profile_id)
    except (ValueError, LookupError) as exc:
        raise _profile_error(exc) from exc
    await core_db.commit()
    return await profiles_payload(core_db, viewer)


# --------------------------------------------------------------------------- favorites


@router.get("/favorites", response_model=None)
async def get_favorites(
    viewer: int = Depends(require_viewer), core_db: AsyncSession = Depends(get_core_db)
) -> dict[str, Any]:
    profile_id = await _active_profile(core_db, viewer)
    await core_db.commit()
    rows = await list_favorites(core_db, viewer, profile_id)
    return {"items": [_item(f.mediacontent) for f in rows if f.mediacontent is not None], "profile_id": profile_id}


@router.post("/favorites", response_model=None)
async def post_favorite(
    body: FavoriteBody, viewer: int = Depends(require_viewer), core_db: AsyncSession = Depends(get_core_db)
) -> dict[str, Any]:
    await _require_content(core_db, body.content_id)
    profile_id = await _active_profile(core_db, viewer)
    await add_favorite(core_db, viewer, profile_id, body.content_id)
    await core_db.commit()
    return {"status": "ok", "profile_id": profile_id}


@router.delete("/favorites/{content_id}", response_model=None)
async def delete_favorite(
    content_id: int, viewer: int = Depends(require_viewer), core_db: AsyncSession = Depends(get_core_db)
) -> dict[str, Any]:
    profile_id = await _active_profile(core_db, viewer)
    removed = await remove_favorite(core_db, viewer, profile_id, content_id)
    await core_db.commit()
    return {"status": "ok", "removed": removed, "profile_id": profile_id}


# --------------------------------------------------------------------------- resume


@router.get("/resume", response_model=None)
async def get_resume_list(
    viewer: int = Depends(require_viewer), core_db: AsyncSession = Depends(get_core_db)
) -> dict[str, Any]:
    profile_id = await _active_profile(core_db, viewer)
    await core_db.commit()
    rows = await list_resume(core_db, viewer, profile_id)
    return {
        "items": [
            {
                **_item(r.mediacontent),
                "position_seconds": r.position_seconds,
                "duration_seconds": r.duration_seconds,
            }
            for r in rows
            if r.mediacontent is not None
        ],
        "profile_id": profile_id,
    }


@router.put("/resume/{content_id}", response_model=None)
async def put_resume(
    content_id: int,
    body: ResumeBody,
    viewer: int = Depends(require_viewer),
    core_db: AsyncSession = Depends(get_core_db),
) -> dict[str, Any]:
    await _require_content(core_db, content_id)
    profile_id = await _active_profile(core_db, viewer)
    await upsert_resume(
        core_db,
        viewer,
        profile_id,
        content_id,
        body.position_seconds,
        duration_seconds=body.duration_seconds,
    )
    await core_db.commit()
    return {"status": "ok", "profile_id": profile_id}


# --------------------------------------------------------------------------- notifications (EP-4, platform store)


class PrefsBody(BaseModel):
    new_content: bool | None = None
    new_episode: bool | None = None
    reminders: bool | None = None
    promos: bool | None = None


class FollowBody(BaseModel):
    numeric_id: int = Field(..., ge=1)


@router.get("/notifications", response_model=None)
async def get_notification_prefs(
    viewer: int = Depends(require_viewer), db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    return await get_prefs(db, viewer)


@router.put("/notifications", response_model=None)
async def put_notification_prefs(
    body: PrefsBody, viewer: int = Depends(require_viewer), db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    flags = {k: v for k, v in body.model_dump().items() if v is not None}
    prefs = await set_prefs(db, viewer, **flags)
    await db.commit()
    return prefs


@router.get("/follows", response_model=None)
async def get_follows(viewer: int = Depends(require_viewer), db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return {"numeric_ids": await list_follows(db, viewer)}


@router.post("/follows", response_model=None)
async def post_follow(
    body: FollowBody, viewer: int = Depends(require_viewer), db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    await add_follow(db, viewer, body.numeric_id)
    await db.commit()
    return {"status": "ok"}


@router.delete("/follows/{numeric_id}", response_model=None)
async def delete_follow(
    numeric_id: int, viewer: int = Depends(require_viewer), db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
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


@router.get("/appearance", response_model=None)
async def get_viewer_appearance(
    viewer: int = Depends(require_viewer), db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    return await get_appearance(db, viewer)


@router.put("/appearance", response_model=None)
async def put_viewer_appearance(
    body: AppearanceBody, viewer: int = Depends(require_viewer), db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    result = await set_appearance(db, viewer, body.layout, body.skin)
    await db.commit()
    return result
