"""Household ViewerProfile seam — named profiles under one telegram_id (cinema /profile).

Favorites and resume are scoped by profile_id. Active profile is stored on core.users.active_profile_id
for cross-device sync. Caller commits.
"""

from __future__ import annotations

import re
from typing import Any

from core.db.models.profile import ViewerProfile
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity_auth.infrastructure.core_identity import get_core_user, upsert_core_user

MAX_PROFILES = 5
DEFAULT_COLOR = "#c96442"
ALLOWED_COLORS = {
    "#c96442",
    "#8a3f28",
    "#d97757",
    "#2a6f6a",
    "#3d5a80",
    "#6b4f3a",
    "#b08968",
    "#5c6b4a",
}


def normalize_name(name: str) -> str:
    cleaned = re.sub(r"\s+", " ", (name or "").strip())
    return cleaned[:64]


def name_key(name: str) -> str:
    return normalize_name(name).casefold()


def _serialize(p: ViewerProfile, *, active_id: int | None) -> dict[str, Any]:
    return {
        "id": p.id,
        "name": p.name,
        "color": p.color,
        "is_kids": bool(p.is_kids),
        "is_active": active_id is not None and p.id == active_id,
        "created_at": p.created_at.isoformat() if p.created_at else None,
    }


async def list_profiles(core_db: AsyncSession, telegram_id: int) -> list[ViewerProfile]:
    stmt = select(ViewerProfile).where(ViewerProfile.owner_telegram_id == telegram_id).order_by(ViewerProfile.id.asc())
    return list((await core_db.execute(stmt)).scalars().all())


async def get_profile(core_db: AsyncSession, telegram_id: int, profile_id: int) -> ViewerProfile | None:
    stmt = select(ViewerProfile).where(
        ViewerProfile.id == profile_id,
        ViewerProfile.owner_telegram_id == telegram_id,
    )
    return (await core_db.execute(stmt)).scalar_one_or_none()


async def ensure_default_profile(
    core_db: AsyncSession,
    telegram_id: int,
    *,
    default_name: str | None = None,
) -> ViewerProfile:
    """Ensure the user has ≥1 profile and an active_profile_id. Creates 'Profil 1' / first_name if empty."""
    user = await upsert_core_user(core_db, telegram_id)
    existing = await list_profiles(core_db, telegram_id)
    if existing:
        if user.active_profile_id is None or not any(p.id == user.active_profile_id for p in existing):
            user.active_profile_id = existing[0].id
            await core_db.flush()
        return next(p for p in existing if p.id == user.active_profile_id)

    display = normalize_name(default_name or user.first_name or "") or "Profil 1"
    profile = ViewerProfile(
        owner_telegram_id=telegram_id,
        name=display,
        name_key=name_key(display),
        color=DEFAULT_COLOR,
        is_kids=False,
    )
    core_db.add(profile)
    await core_db.flush()
    user.active_profile_id = profile.id
    await core_db.flush()
    return profile


async def resolve_active_profile_id(core_db: AsyncSession, telegram_id: int) -> int:
    profile = await ensure_default_profile(core_db, telegram_id)
    return profile.id


async def create_profile(
    core_db: AsyncSession,
    telegram_id: int,
    *,
    name: str,
    color: str | None = None,
    is_kids: bool = False,
) -> ViewerProfile:
    await ensure_default_profile(core_db, telegram_id)
    count = (
        await core_db.execute(
            select(func.count()).select_from(ViewerProfile).where(ViewerProfile.owner_telegram_id == telegram_id)
        )
    ).scalar_one()
    if count >= MAX_PROFILES:
        raise ValueError("profile_limit")

    display = normalize_name(name)
    if not display:
        raise ValueError("name_required")
    key = name_key(display)
    accent = (color or DEFAULT_COLOR).lower()
    if accent not in ALLOWED_COLORS:
        raise ValueError("invalid_color")

    profile = ViewerProfile(
        owner_telegram_id=telegram_id,
        name=display,
        name_key=key,
        color=accent,
        is_kids=bool(is_kids),
    )
    try:
        async with core_db.begin_nested():
            core_db.add(profile)
            await core_db.flush()
    except IntegrityError as exc:
        raise ValueError("name_taken") from exc
    return profile


async def update_profile(
    core_db: AsyncSession,
    telegram_id: int,
    profile_id: int,
    *,
    name: str | None = None,
    color: str | None = None,
    is_kids: bool | None = None,
) -> ViewerProfile:
    profile = await get_profile(core_db, telegram_id, profile_id)
    if profile is None:
        raise LookupError("not_found")
    try:
        async with core_db.begin_nested():
            if name is not None:
                display = normalize_name(name)
                if not display:
                    raise ValueError("name_required")
                profile.name = display
                profile.name_key = name_key(display)
            if color is not None:
                accent = color.lower()
                if accent not in ALLOWED_COLORS:
                    raise ValueError("invalid_color")
                profile.color = accent
            if is_kids is not None:
                profile.is_kids = bool(is_kids)
            await core_db.flush()
    except ValueError:
        raise
    except IntegrityError as exc:
        raise ValueError("name_taken") from exc
    return profile


async def delete_profile(core_db: AsyncSession, telegram_id: int, profile_id: int) -> None:
    profiles = await list_profiles(core_db, telegram_id)
    if len(profiles) <= 1:
        raise ValueError("last_profile")
    target = next((p for p in profiles if p.id == profile_id), None)
    if target is None:
        raise LookupError("not_found")
    user = await get_core_user(core_db, telegram_id)
    await core_db.delete(target)
    await core_db.flush()
    remaining = [p for p in profiles if p.id != profile_id]
    if user and user.active_profile_id == profile_id:
        user.active_profile_id = remaining[0].id
        await core_db.flush()


async def activate_profile(core_db: AsyncSession, telegram_id: int, profile_id: int) -> ViewerProfile:
    profile = await get_profile(core_db, telegram_id, profile_id)
    if profile is None:
        raise LookupError("not_found")
    user = await upsert_core_user(core_db, telegram_id)
    user.active_profile_id = profile.id
    await core_db.flush()
    return profile


async def profiles_payload(core_db: AsyncSession, telegram_id: int) -> dict[str, Any]:
    await ensure_default_profile(core_db, telegram_id)
    user = await get_core_user(core_db, telegram_id)
    active_id = user.active_profile_id if user else None
    items = await list_profiles(core_db, telegram_id)
    return {
        "active_profile_id": active_id,
        "max_profiles": MAX_PROFILES,
        "colors": sorted(ALLOWED_COLORS),
        "items": [_serialize(p, active_id=active_id) for p in items],
    }
