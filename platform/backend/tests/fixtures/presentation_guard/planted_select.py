"""Planted violation for the presentation guard: a presentation module that builds SQL itself. Never imported."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models import File


async def list_files(db: AsyncSession) -> Any:
    return await db.execute(select(File))
