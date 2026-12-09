"""admin/register telegram flip + telegram_variants (ADR-027)."""

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.presentation.api.public_stream as ps
from app.infrastructure.database import Base
from app.infrastructure.models import PublicTitle
from app.modules.access_entitlement.infrastructure.public_titles import get_public_title

ADMIN_TOKEN = "test-admin-token"  # noqa: S105


async def _new_db():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _proxy_flip_flow():
    engine, Session = await _new_db()
    async with Session() as db:
        db.add(
            PublicTitle(
                tezkino_id="as-18427",
                source_type="proxy",
                stream_url="https://cdn.example/a.mp4",
                stream_variants='{"720p":"https://cdn.example/a.mp4"}',
            )
        )
        await db.commit()

        res = await ps.admin_register(
            ps.AdminRegisterRequest(
                id="as-18427",
                messageId=4,
                telegramVariants={"480p": 3, "720p": 4, "1080p": 5},
                title="POC film",
            ),
            db,
            authorization=f"Bearer {ADMIN_TOKEN}",
        )
        assert res["entry"]["sourceType"] == "telegram"
        assert res["entry"]["messageId"] == 4
        assert res["entry"]["telegramVariants"] == {"480p": 3, "720p": 4, "1080p": 5}

        row = await get_public_title(db, "as-18427")
        assert row is not None
        assert row.source_type == "telegram"
        assert row.channel_message_id == 4
        assert row.stream_url is None
        assert row.stream_variants is None
        assert '"720p":4' in (row.telegram_variants or "")
    await engine.dispose()


def test_admin_register_flips_proxy_to_telegram(monkeypatch):
    monkeypatch.setattr(ps.settings, "admin_token", ADMIN_TOKEN)
    asyncio.run(_proxy_flip_flow())
