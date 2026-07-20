"""Separate 'core store' for the platform (Strangler Pattern, Sprint 1.9 phase-1b).

The platform mirrors canonical identity/resume into the transport-independent `core` package via a SEPARATE
engine/DB (`core_database_url`). This keeps the migration non-breaking: no `users` table-name collision with
platform's own DB, no cross-DB FK coupling. Full unification onto one DB is a later, explicitly-breaking phase.

Dialect support (2026-07-20 audit, measured): **SQLite + Postgres** — both CI-tested. **MySQL is NOT
supported**: no async driver is declared, no CI leg exists, and `nulls_last()` (used on every browse/search)
has no MySQL equivalent. Do not read this module as MySQL-ready.
"""

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from core.db.models import Base as CoreBase

from .config import get_settings

_settings = get_settings()
_url = make_url(_settings.core_database_url)
if _url.drivername == "postgresql":
    _url = _url.set(drivername="postgresql+asyncpg")
elif _url.drivername == "sqlite":
    _url = _url.set(drivername="sqlite+aiosqlite")

core_engine = create_async_engine(_url, echo=False, pool_pre_ping=True)
core_async_session = async_sessionmaker(core_engine, class_=AsyncSession, expire_on_commit=False)


async def init_core_schema() -> None:
    """core sxemasini yaratadi (create_all). Ilova ishga tushganda bir marta chaqiriladi (alembic yo'q dev'da)."""
    async with core_engine.begin() as conn:
        await conn.run_sync(CoreBase.metadata.create_all)


async def get_core_db():
    """FastAPI dependency — core store sessiyasi (Catalog/Search modullari o'qish uchun ishlatadi)."""
    async with core_async_session() as session:
        yield session
