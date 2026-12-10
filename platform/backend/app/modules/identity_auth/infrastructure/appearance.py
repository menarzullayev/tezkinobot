"""Viewer appearance queries (the stored layout and skin per telegram_id). Same statements as the former module.

Functions run on the caller's session; set_appearance flushes and the caller commits.
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models import ViewerAppearance
from app.modules.identity_auth.domain.appearance import DEFAULT_LAYOUT, DEFAULT_SKIN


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
