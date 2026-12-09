"""Postgres ORM smoke — catches reviewer F1 (enum value) + ADR-007 substring-search parity on a native schema.

Assumes `core/alembic` has already been upgraded against the database in `DB_URL` (native enum TYPE present).
Then, via the ORM:
  - inserts Movie/Series/Cartoon (binds the enum) — pre-F1 this raised `invalid input value for enum` on PG;
  - reads back polymorphically;
  - searches incl. a NULL-description row + a PARTIAL substring (ADR-007: dev/prod parity).

Exits non-zero on any failure so CI fails loudly. Idempotent (truncates first). Run from repo root:
    DB_URL=postgresql+asyncpg://... python scripts/pg_orm_smoke.py
"""

import asyncio
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
if f"{_ROOT}/core/src" not in sys.path:
    sys.path.insert(0, f"{_ROOT}/core/src")

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

from core.db.models.media import Cartoon, Movie, Series  # noqa: E402
from core.db.queries.media_queries import (  # noqa: E402
    get_media_content_by_id,
    search_media_content_by_title,
)


async def main() -> None:
    db_url = os.environ["DB_URL"]
    assert "postgresql" in db_url, f"DB_URL must be postgres, got {db_url!r}"
    engine = create_async_engine(db_url)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as db:
        await db.execute(text("TRUNCATE mediacontent RESTART IDENTITY CASCADE"))
        await db.commit()

        # F1: ORM inserts must bind the lowercase enum value against the native migration enum TYPE.
        # is_published=True so the published-only default query layer returns them (security fix).
        db.add(
            Movie(
                numeric_id=1,
                title="Kalaxari tuzogi",
                description="sahro film",
                is_published=True,
            )
        )
        db.add(
            Series(
                numeric_id=2, title="Serial nomi", description=None, is_published=True
            )
        )  # NULL description
        db.add(
            Cartoon(
                numeric_id=3,
                title="Multfilm",
                description="bolalar",
                is_animated_series=True,
                is_published=True,
            )
        )
        await db.commit()

        stored = dict(
            (
                await db.execute(
                    text("SELECT numeric_id, content_type FROM mediacontent")
                )
            ).all()
        )
        assert stored == {1: "movie", 2: "series", 3: "cartoon"}, (
            f"enum stored wrong: {stored}"
        )

        m = await get_media_content_by_id(db, 1)
        assert type(m).__name__ == "Movie" and m.content_type.value == "movie", (
            "polymorphic read failed"
        )

        # ADR-007: substring ILIKE search on Postgres must match SQLite semantics.
        # NULL-description row found by title:
        assert [
            x.numeric_id for x in await search_media_content_by_title(db, "serial")
        ] == [2]
        # description-substring search works:
        assert [
            x.numeric_id for x in await search_media_content_by_title(db, "sahro")
        ] == [1]
        # PARTIAL-substring of a title (the AUD-F case): 'alax' inside 'Kalaxari' must match on Postgres too
        assert [
            x.numeric_id for x in await search_media_content_by_title(db, "alax")
        ] == [1]
        # non-english language filter must not raise (no regconfig coupling anymore)
        await search_media_content_by_title(db, "kalax", language="uz")

    await engine.dispose()
    print(
        "pg_orm_smoke: OK (F1 enum value, ADR-007 substring search parity, F3 null-desc)"
    )


if __name__ == "__main__":
    asyncio.run(main())
