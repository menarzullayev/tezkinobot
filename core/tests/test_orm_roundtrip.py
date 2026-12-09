"""ORM insert->read->search round-trip (regression for reviewer F1/F3).

The dialect-aware migration + ORM must AGREE on the stored enum representation. SQLAlchemy defaults to the
enum member NAME ('MOVIE'); the migration + DTOs use the lowercase `.value` ('movie'). Without
`values_callable`, ORM inserts bind 'MOVIE' and fail against the migration's lowercase enum on Postgres.
This test asserts the stored value is the lowercase `.value`, polymorphic read-back works, and NULL-description
rows stay searchable (COALESCE). Runs on SQLite (create_all); the Postgres/native-enum + GIN-index path is
covered by scripts/pg_orm_smoke.py in CI.
"""

import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from core.db.models import Base
from core.db.models.media import Cartoon, Movie, Series
from core.db.queries.media_queries import get_media_content_by_id, search_media_content_by_title


async def _flow() -> None:
    engine = create_async_engine(
        "sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as db:
        db.add(
            Movie(
                numeric_id=1, title="Kalaxari tuzogi", description="sahro film", is_published=True
            )
        )
        db.add(
            Series(numeric_id=2, title="Serial nomi", description=None, is_published=True)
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

        # F1: content_type stored as the lowercase `.value`, NOT the member name — matches the migration/DTO
        stored: dict[int, str] = dict(
            (await db.execute(text("SELECT numeric_id, content_type FROM mediacontent"))).all()
        )
        assert stored == {1: "movie", 2: "series", 3: "cartoon"}, stored

        # polymorphic read-back maps the stored value back to the right subclass + enum member
        m = await get_media_content_by_id(db, 1)
        assert m is not None
        assert type(m).__name__ == "Movie"
        assert m.content_type.value == "movie"

        # F3: NULL-description row is still searchable by title (COALESCE, not dropped)
        assert [x.numeric_id for x in await search_media_content_by_title(db, "serial")] == [2]
        # description-word search works (both dialects search title+description)
        assert [x.numeric_id for x in await search_media_content_by_title(db, "sahro")] == [1]

    await engine.dispose()


def test_orm_enum_value_and_search_roundtrip() -> None:
    asyncio.run(_flow())
