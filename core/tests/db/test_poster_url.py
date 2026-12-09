"""poster_url write-layer round-trip: a public poster image URL flows through the core admin write layer and
serializes on the public read DTO (display metadata, ADR-003 — NOT a stream source, unlike telegram_file_id).

Asserts create_content persists poster_url (it's a MediaContent column, so the `_clean_fields` column-allowlist
lets it through — it is NOT on the write denylist), update_content changes it, and MediaContentRead exposes it
while telegram_file_id stays excluded. Runs on SQLite (create_all).
"""

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from core.db.models import Base
from core.db.models.enums import MediaContentType
from core.db.queries.admin_queries import create_content, update_content
from core.schemas.content import MediaContentRead

_POSTER = "https://asilmedia.org/uploads/mini/shortstory/31/poster.webp"
_POSTER2 = "https://asilmedia.org/uploads/mini/shortstory/6c/poster2.webp"


async def _flow() -> None:
    engine = create_async_engine(
        "sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as db:
        # create_content accepts poster_url via the mapper-column allowlist (not on the write denylist)
        content = await create_content(
            db,
            MediaContentType.MOVIE,
            {
                "numeric_id": 4242,
                "title": "Poster film",
                "poster_url": _POSTER,
                "is_published": True,
            },
        )
        await db.commit()
        assert content.poster_url == _POSTER

        # the public read DTO serializes poster_url, never the raw watch-source telegram_file_id
        dto = MediaContentRead.model_validate(content)
        assert dto.poster_url == _POSTER
        assert "poster_url" in dto.model_dump()
        assert "telegram_file_id" not in dto.model_dump()

        # update_content changes the poster
        updated = await update_content(db, content.id, {"poster_url": _POSTER2})
        await db.commit()
        assert updated is not None and updated.poster_url == _POSTER2
    await engine.dispose()


def test_poster_url_roundtrip_create_read() -> None:
    asyncio.run(_flow())
