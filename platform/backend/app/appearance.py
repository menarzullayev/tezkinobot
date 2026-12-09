"""Viewer appearance (layout + skin) — the single source of truth for the allowed values.

Mirrors the frontend registries (platform/cinema/src/skins/registry.ts, layouts/index.ts); docs/design/
2026-11-13-appearance-system.md is the contract. Keep the two tuples below the ONLY place the backend lists them.
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models import ViewerAppearance

LAYOUTS: tuple[str, ...] = ("classic", "afisha", "kod", "arxiv")
SKINS: tuple[str, ...] = (
    "native",
    "dashboard",
    "swiss",
    "flat",
    "material",
    "editorial",
    "neobrutalism",
    "terminal",
    "glass",
    "neumorphism",
    "clay",
    "aurora",
    "skeuomorphism",
)
DEFAULT_LAYOUT = "classic"
DEFAULT_SKIN = "native"


async def get_appearance(db: AsyncSession, telegram_id: int) -> dict[str, Any]:
    row = (
        await db.execute(select(ViewerAppearance).where(ViewerAppearance.telegram_id == telegram_id))
    ).scalar_one_or_none()
    if row is None:
        return {"layout": DEFAULT_LAYOUT, "skin": DEFAULT_SKIN, "stored": False}
    return {"layout": row.layout, "skin": row.skin, "stored": True}


async def set_appearance(db: AsyncSession, telegram_id: int, layout: str, skin: str) -> dict[str, Any]:
    """Upsert the viewer's choice (values must already be validated). Caller commits."""
    row = (
        await db.execute(select(ViewerAppearance).where(ViewerAppearance.telegram_id == telegram_id))
    ).scalar_one_or_none()
    if row is None:
        row = ViewerAppearance(telegram_id=telegram_id, layout=layout, skin=skin)
        db.add(row)
    else:
        row.layout = layout
        row.skin = skin
    await db.flush()
    return {"layout": row.layout, "skin": row.skin, "stored": True}
