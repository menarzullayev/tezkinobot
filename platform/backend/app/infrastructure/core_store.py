"""Separate 'core store' for the platform (Strangler Pattern, Sprint 1.9 phase-1b).

The platform mirrors canonical identity/resume into the transport-independent `core` package via a SEPARATE
engine/DB (`core_database_url`). This keeps the migration non-breaking: no `users` table-name collision with
platform's own DB, no cross-DB FK coupling. Full unification onto one DB is a later, explicitly-breaking phase.

Dialect support (2026-07-20 audit, measured): **SQLite + Postgres** — both CI-tested. **MySQL is NOT
supported**: no async driver is declared, no CI leg exists, and `nulls_last()` (used on every browse/search)
has no MySQL equivalent. Do not read this module as MySQL-ready.
"""

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from pathlib import Path

from core.db.models import Base as CoreBase
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings

logger = logging.getLogger(__name__)

_settings = get_settings()
_url = make_url(_settings.core_database_url)
if _url.drivername == "postgresql":
    _url = _url.set(drivername="postgresql+asyncpg")
elif _url.drivername == "sqlite":
    _url = _url.set(drivername="sqlite+aiosqlite")

core_engine = create_async_engine(_url, echo=False, pool_pre_ping=True)
core_async_session = async_sessionmaker(core_engine, class_=AsyncSession, expire_on_commit=False)


def _alembic_upgrade_core() -> None:
    """Apply core alembic migrations against the platform's CORE_DATABASE_URL (H4-f)."""
    # Async driver URL for core/alembic/env.py (async_engine_from_config).
    core_url = str(_url)
    # Must set BEFORE importing core.config.settings — that module constructs Settings() at import
    # time and requires DB_URL (platform .env only has CORE_DATABASE_URL).
    os.environ["DB_URL"] = core_url

    import core.config.settings as core_settings_mod

    # env.py reads the already-constructed `settings.DB_URL`; align it with the platform core store.
    core_settings_mod.settings.DB_URL = core_url

    from alembic.config import Config

    from alembic import command

    # Repo checkout: <root>/platform/backend/app/infrastructure/core_store.py (root = parents[4]).
    # Docker image: /app/app/infrastructure/core_store.py with core/ next to app/ (root = parents[2]).
    here = Path(__file__).resolve()
    repo_root = next(
        (
            r
            for r in (here.parents[i] for i in (4, 2) if i < len(here.parents))
            if (r / "core" / "alembic.ini").is_file()
        ),
        here.parents[2],
    )
    cfg = Config(str(repo_root / "core" / "alembic.ini"))
    command.upgrade(cfg, "head")


async def init_core_schema() -> None:
    """Bring core schema to alembic head (H4-f). Escape: ``TEZKINO_SCHEMA_MODE=create_all``."""
    mode = os.getenv("TEZKINO_SCHEMA_MODE", "alembic").lower()
    if mode == "create_all":
        async with core_engine.begin() as conn:
            await conn.run_sync(CoreBase.metadata.create_all)
        logger.warning("init_core_schema used create_all (TEZKINO_SCHEMA_MODE=create_all)")
        return

    await asyncio.to_thread(_alembic_upgrade_core)
    logger.info("core schema at alembic head")


async def get_core_db() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency — core store sessiyasi (Catalog/Search modullari o'qish uchun ishlatadi)."""
    async with core_async_session() as session:
        yield session
