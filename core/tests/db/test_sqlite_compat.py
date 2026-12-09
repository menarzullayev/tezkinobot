"""SQLite parity guards — the three defects the 2026-07-20 portability audit found in the LIVE store.

core runs on SQLite (dev + prod today) and Postgres (CI). SQLite silently differs from Postgres in ways that
are data bugs, not style issues, so each one is pinned here:

1. Foreign keys are OFF by default in SQLite — `ON DELETE CASCADE` is inert and deleting a title leaves orphan
   `favorites`/`resume` rows. Postgres enforces them, so this diverges only in production-on-SQLite.
2. SQLite's built-in `lower()` is ASCII-only. `ilike()` compiles to `lower(x) LIKE lower(?)` on SQLite, so a
   Cyrillic search is case-SENSITIVE there and case-insensitive on Postgres — a user-visible difference for a
   catalog that carries Russian titles.
3. `get_db_url()` appends a libpq-only `options=-csearch_path=...` parameter with no dialect check, which a
   non-Postgres driver rejects.
"""

import asyncio

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from core.db.models import Base
from core.db.models.media import Movie
from core.db.models.user import User
from core.db.queries.media_queries import search_media_content_by_title


async def _session_factory() -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    # NOTE: deliberately NO `check_same_thread: False`. That flag disables SQLite's thread-affinity check and
    # hides the exact failure mode this module must get right — the first version of the fix touched the raw
    # sqlite3 handle from the wrong thread, and these tests still passed because the flag was set.
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


# ─────────────────────────── 1. foreign keys enforced ───────────────────────────


async def _fk_flow() -> None:
    engine, Session = await _session_factory()
    async with Session() as db:
        pragma = (await db.execute(text("PRAGMA foreign_keys"))).scalar()
        assert pragma == 1, (
            "SQLite foreign_keys is OFF — ON DELETE CASCADE is inert and orphans accumulate"
        )

        # A child row pointing at a non-existent parent must be rejected, exactly as Postgres would.
        # ORM for the parents so every Python-side default is applied.
        db.add_all([Movie(numeric_id=1, title="Yetim", is_published=True), User(telegram_id=7)])
        await db.commit()

        # Raw INSERT for the child, so the ORM cannot mask the constraint: mediacontent 999999 does not
        # exist, so the FK must reject this. With foreign_keys OFF (SQLite's default) it silently succeeds.
        with pytest.raises(IntegrityError):
            await db.execute(
                text(
                    "INSERT INTO favorites (user_telegram_id, mediacontent_id, created_at, updated_at) "
                    "VALUES (7, 999999, :n, :n)"
                ),
                {"n": "2026-07-20 00:00:00"},
            )
            await db.commit()
        await db.rollback()
    await engine.dispose()


def test_sqlite_enforces_foreign_keys() -> None:
    asyncio.run(_fk_flow())


# ─────────────────────────── 2. unicode-aware case folding ───────────────────────────


async def _cyrillic_flow() -> None:
    engine, Session = await _session_factory()
    async with Session() as db:
        db.add(Movie(numeric_id=42, title="Звёздные Войны 9: Скайуокер Восход", is_published=True))
        await db.commit()

        for query in ("Звёздные", "звёздные", "ЗВЁЗДНЫЕ", "звЁзДные"):
            found = await search_media_content_by_title(db, query)
            assert len(found) == 1, (
                f"Cyrillic search {query!r} is case-sensitive on SQLite (got {len(found)})"
            )

        # Latin must keep working, and a non-match must still not match.
        db.add(Movie(numeric_id=43, title="Superqiz", is_published=True))
        await db.commit()
        assert len(await search_media_content_by_title(db, "superqiz")) == 1
        assert await search_media_content_by_title(db, "yo'q-bunday-film") == []
    await engine.dispose()


def test_cyrillic_search_is_case_insensitive_on_sqlite() -> None:
    asyncio.run(_cyrillic_flow())


async def _lower_flow() -> None:
    """The fix works by overriding SQLite's `lower()`; assert the SQL function itself, not just the query."""
    engine, Session = await _session_factory()
    async with Session() as db:
        folded = (await db.execute(text("SELECT lower('ЩУКА Ы')"))).scalar()
        assert folded == "щука ы", f"SQLite lower() is still ASCII-only (got {folded!r})"
    await engine.dispose()


def test_sqlite_lower_is_unicode_aware() -> None:
    asyncio.run(_lower_flow())


# ─────────────────────────── 3. schema option is Postgres-only ───────────────────────────


def test_schema_name_option_is_not_applied_to_non_postgres_urls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`options=-csearch_path=` is libpq syntax. Appending it to a SQLite/MySQL URL breaks the connection,
    so the setting must be a no-op off Postgres rather than a latent mine."""
    from core.config import settings as settings_module
    from core.db import session as session_module

    monkeypatch.setattr(settings_module.settings, "DB_SCHEMA_NAME", "tezkino", raising=False)

    for url in ("sqlite+aiosqlite:///./x.db", "mysql+aiomysql://u:p@h/db"):
        monkeypatch.setattr(settings_module.settings, "DB_URL", url, raising=False)
        assert session_module.get_db_url() == url, (
            f"schema option leaked into a non-Postgres URL: {url}"
        )

    # Postgres keeps the behaviour it was written for.
    monkeypatch.setattr(
        settings_module.settings, "DB_URL", "postgresql+asyncpg://u:p@h/db", raising=False
    )
    rendered = session_module.get_db_url()
    assert "search_path" in rendered and "tezkino" in rendered


def test_select_still_works_after_compat_hooks() -> None:
    """Sanity: the connect hooks must not break ordinary querying."""

    async def flow() -> None:
        engine, Session = await _session_factory()
        async with Session() as db:
            db.add(Movie(numeric_id=99, title="Oddiy", is_published=True))
            await db.commit()
            rows = (await db.execute(select(User))).scalars().all()
            assert rows == []
        await engine.dispose()

    asyncio.run(flow())
