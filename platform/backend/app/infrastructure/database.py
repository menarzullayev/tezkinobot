"""
Database setup with SQLAlchemy async support.
Supports both SQLite (for development) and PostgreSQL (for production).
"""

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings

settings = get_settings()
logger = logging.getLogger(__name__)

# Convert database URL for async drivers and handle query params
url = make_url(settings.database_url)

if url.drivername == "postgresql":
    url = url.set(drivername="postgresql+asyncpg")
    # Remove 'schema' from query params if present (asyncpg doesn't support it in connect args)
    if "schema" in url.query:
        query = dict(url.query)
        del query["schema"]
        url = url.set(query=query)
elif url.drivername == "sqlite":
    url = url.set(drivername="sqlite+aiosqlite")

engine = create_async_engine(
    url,
    echo=False,
    pool_pre_ping=True,
    pool_recycle=1800,  # Recycle connections every 30 minutes
    pool_size=40,  # Increased pool size for high concurrency
    max_overflow=20,  # Allow more overflow connections
)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def ping(db: AsyncSession) -> None:
    """Cheap liveness probe on the caller's session (the admin panel's DB line). Raises on failure."""
    await db.execute(text("SELECT 1"))


async def get_db() -> AsyncIterator[AsyncSession]:
    """Dependency for getting database session."""
    async with async_session() as session:
        try:
            yield session
        finally:
            await session.close()


def _alembic_upgrade_platform() -> None:
    """Apply platform alembic migrations to head (H4-f)."""
    from alembic.config import Config

    from alembic import command

    # app/infrastructure/database.py -> app/infrastructure -> app -> backend (or /app in the image).
    backend = Path(__file__).resolve().parents[2]
    cfg = Config(str(backend / "alembic.ini"))
    command.upgrade(cfg, "head")


async def init_db() -> None:
    """Bring platform schema to alembic head (H4-f).

    Escape hatch for emergency/local experiments: ``TEZKINO_SCHEMA_MODE=create_all``.
    Unit tests that need tables use their own in-memory engines + create_all and do not call this.
    """
    mode = os.getenv("TEZKINO_SCHEMA_MODE", "alembic").lower()
    if mode == "create_all":
        from . import models  # noqa: F401

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.warning("init_db used create_all (TEZKINO_SCHEMA_MODE=create_all)")
        return

    await asyncio.to_thread(_alembic_upgrade_platform)
    logger.info("platform schema at alembic head")
