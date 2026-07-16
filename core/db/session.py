"""core async engine + session factory.

Engine/sessionmaker **lazy** yaratiladi (`get_engine()`/`get_sessionmaker()` birinchi chaqiruvda) —
shu sabab `core.db.session` import qilish DB driver'ni (asyncpg) talab qilmaydi. Bu import-purity va
DB'siz unit-testlarni ta'minlaydi. Hech qanday aiogram/fastapi bog'liqligi yo'q (ADR-001).
"""

from typing import Any, AsyncGenerator, Dict, Optional

from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from core.config.settings import settings

_engine: Optional[AsyncEngine] = None
_sessionmaker: Optional[async_sessionmaker[AsyncSession]] = None


def get_db_url() -> str:
    """DB ulanish URL — kerak bo'lsa Postgres `search_path` schema optioni bilan."""
    db_url: str = settings.DB_URL
    if settings.DB_SCHEMA_NAME:
        url_obj = make_url(db_url)
        current_options = url_obj.query.get("options", "")
        new_options = f"-csearch_path%3D{settings.DB_SCHEMA_NAME}"
        url_obj.query["options"] = f"{current_options}&{new_options}" if current_options else new_options
        db_url = str(url_obj)
    return db_url


def get_engine() -> AsyncEngine:
    """Async engine (lazy singleton). Birinchi chaqiruvda driver import qilinadi."""
    global _engine
    if _engine is None:
        engine_args: Dict[str, Any] = {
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
        session_args: Dict[str, Any] = {
            "autoflush": False,
            "bind": get_engine(),
            "class_": AsyncSession,
            "expire_on_commit": False,
        }
        if settings.DB_ISOLATION_LEVEL:
            session_args["isolation_level"] = settings.DB_ISOLATION_LEVEL
        _sessionmaker = async_sessionmaker(**session_args)
    return _sessionmaker


async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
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
