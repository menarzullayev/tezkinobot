"""Alembic muhiti — platforma (modulli Tezkino platformasi, ADR-006).

`target_metadata = platform Base.metadata` — FAQAT platforma jadvallari (users, folders, files,
watch_progress, login_codes, public_titles, auth_sessions). core/ — ALOHIDA store, `core/alembic` bilan
boshqariladi (ADR-004/006 separate core store). Bu migratsiya core katalog jadvallariga tegmaydi.

DB-flexible (owner mandati): `settings.database_url` o'qiladi va `app/database.py` kabi async drayverga
o'giriladi (sqlite -> aiosqlite, postgresql -> asyncpg). SQLite uchun batch mode (kelajakdagi ALTER'lar uchun).
"""

import asyncio
import os
import sys
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context

# `app` (platform) va `core` importlarini invocation cwd'dan qat'i nazar ta'minlash
_HERE = os.path.dirname(os.path.abspath(__file__))  # platform/backend/alembic
_BACKEND = os.path.dirname(_HERE)  # platform/backend
_ROOT = os.path.dirname(os.path.dirname(_BACKEND))  # repo ildizi (core/ shu yerda)
for _p in (_BACKEND, _ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.database import Base  # noqa: E402
from app.config import get_settings  # noqa: E402
import app.models  # noqa: E402, F401  — platforma jadvallarini Base.metadata'ga ro'yxatdan o'tkazadi
import app.auth_session  # noqa: E402, F401  — auth_sessions jadvalini ro'yxatdan o'tkazadi
import app.refresh_session  # noqa: E402, F401  — refresh_sessions (SEC6)
import app.promo  # noqa: E402, F401  — promo_codes + promo_redemptions jadvallarini ro'yxatdan o'tkazadi


def _async_url(raw: str) -> str:
    """DB URL'ni async drayverga o'giradi (app/database.py bilan bir xil mantiq)."""
    url = make_url(raw)
    if url.drivername == "postgresql":
        url = url.set(drivername="postgresql+asyncpg")
        if "schema" in url.query:
            query = dict(url.query)
            del query["schema"]
            url = url.set(query=query)
    elif url.drivername == "sqlite":
        url = url.set(drivername="sqlite+aiosqlite")
    return url.render_as_string(hide_password=False)


config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

db_url = _async_url(get_settings().database_url)
config.set_main_option("sqlalchemy.url", db_url)
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=db_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    # batch mode FAQAT SQLite uchun (cheklangan ALTER); Postgres'da keraksiz/destruktiv table-copy'dan qochish (F6).
    render_as_batch = connection.dialect.name == "sqlite"
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=render_as_batch,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
