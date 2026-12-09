"""core async engine + session factory.

Engine/sessionmaker **lazy** yaratiladi (`get_engine()`/`get_sessionmaker()` birinchi chaqiruvda) —
shu sabab `core.db.session` import qilish DB driver'ni (asyncpg) talab qilmaydi. Bu import-purity va
DB'siz unit-testlarni ta'minlaydi. Hech qanday aiogram/fastapi bog'liqligi yo'q (ADR-001).
"""

from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from core.config.settings import settings

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def get_db_url() -> str:
    """DB ulanish URL — kerak bo'lsa Postgres `search_path` schema optioni bilan.

    `URL.query` immutable (SQLAlchemy 2.0) — `url_obj.set(query=...)` yangi URL qaytaradi (mutatsiya EMAS, aks
    holda `TypeError: immutabledict object is immutable`). libpq `options` ichidagi qism qiymatlari **bo'shliq**
    bilan ajraladi (`&` emas). `render_as_string(hide_password=False)` — parolni saqlaydi (`str(url)` uni `***`
    qilib maskalaydi va ulanish buziladi).
    """
    db_url: str = settings.DB_URL
    if settings.DB_SCHEMA_NAME:
        url_obj = make_url(db_url)
        # `options=-csearch_path=...` is libpq syntax. Appending it to a SQLite or MySQL URL produces a
        # connect-time failure (and, once URL-encoded as `%3D`, an alembic.ini interpolation error before
        # that), so the setting must be a no-op off Postgres rather than a latent mine. core runs on SQLite
        # in production today, which is exactly the case that would have broken.
        if not url_obj.get_backend_name().startswith("postgres"):
            return db_url
        current_options = str(url_obj.query.get("options", ""))
        search_path_opt = (
            f"-csearch_path={settings.DB_SCHEMA_NAME}"  # literal '='; render_as_string kodlaydi
        )
        combined = (
            f"{current_options} {search_path_opt}".strip() if current_options else search_path_opt
        )
        url_obj = url_obj.set(query={**url_obj.query, "options": combined})
        db_url = url_obj.render_as_string(hide_password=False)
    return db_url


def get_engine() -> AsyncEngine:
    """Async engine (lazy singleton). Birinchi chaqiruvda driver import qilinadi."""
    global _engine
    if _engine is None:
        engine_args: dict[str, Any] = {
            "echo": settings.DB_ECHO,
            "pool_pre_ping": settings.DB_POOL_PRE_PING,
            "pool_size": settings.DB_POOL_SIZE,
            "max_overflow": settings.DB_MAX_OVERFLOW,
            "pool_recycle": settings.DB_POOL_RECYCLE,
            "future": True,
        }
        _engine = create_async_engine(get_db_url(), **engine_args)
    return _engine


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """Async session factory (lazy singleton)."""
    global _sessionmaker
    if _sessionmaker is None:
        session_args: dict[str, Any] = {
            "autoflush": False,
            "bind": get_engine(),
            "class_": AsyncSession,
            "expire_on_commit": False,
        }
        if settings.DB_ISOLATION_LEVEL:
            session_args["isolation_level"] = settings.DB_ISOLATION_LEVEL
        _sessionmaker = async_sessionmaker(**session_args)
    return _sessionmaker


async def get_async_session() -> AsyncGenerator[AsyncSession]:
    """Bir sessiya beradi; muvaffaqiyatda commit, xatoda rollback, oxirida close."""
    session = get_sessionmaker()()
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()
