"""film_delivery unit tests (mocked copy_message)."""

import asyncio
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock

from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import PublicTitle
from app.tgbot import film_delivery as fd

ADMIN_TOKEN = "unused"  # noqa: S105


class _User:
    id = 555
    is_bot = False


class _Chat:
    id = 555
    type = "private"


class _Message:
    answer: Any  # the test assigns an AsyncMock after construction

    def __init__(self, bot):
        self.from_user = _User()
        self.chat = _Chat()
        self.bot = bot


async def _new_db():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _delivery_flow():
    engine, Session = await _new_db()
    async with Session() as db:
        db.add(
            PublicTitle(
                tezkino_id="as-18427",
                source_type="telegram",
                channel_message_id=4,
                telegram_variants='{"480p":3,"720p":4,"1080p":5}',
                access_policy="free_public",
            )
        )
        await db.commit()

    bot = MagicMock()
    bot.copy_message = AsyncMock(return_value=MagicMock(message_id=100))
    msg = _Message(bot)
    msg.answer = AsyncMock()

    # Patch DB session factory used inside film_delivery
    import app.tgbot.film_delivery as mod

    original = vars(mod)["async_session"]  # not declared by the module; patched by name

    class _SessionCtx:
        def __init__(self, session_factory):
            self.session_factory = session_factory

        async def __aenter__(self):
            self.session = self.session_factory()
            return await self.session.__aenter__()

        async def __aexit__(self, *args):
            return await self.session.__aexit__(*args)

    vars(mod)["async_session"] = lambda: _SessionCtx(Session)

    try:
        handled = await mod.deliver_film_copy(
            cast(Message, msg), "Test film", 18427, "direct"
        )  # stand-in with the attributes the copy path reads
        assert handled is True
        bot.copy_message.assert_awaited()
        call_kw = bot.copy_message.await_args.kwargs
        assert call_kw["message_id"] == 4
    finally:
        vars(mod)["async_session"] = original

    await engine.dispose()


def test_deliver_film_copy_telegram(monkeypatch):
    monkeypatch.setattr(fd.settings, "telegram_storage_channel_id", -1003925522438)
    asyncio.run(_delivery_flow())


def test_unknown_access_policy_is_denied_before_any_context(monkeypatch):
    """A title whose access_policy is not a known value is denied with reason unknown_policy (fail-closed)."""
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _session_ctx(session_factory):
        async with session_factory() as session:
            yield session

    async def _flow():
        engine, Session = await _new_db()
        async with Session() as db:
            db.add(
                PublicTitle(
                    tezkino_id="as-99999",
                    source_type="telegram",
                    channel_message_id=5,
                    telegram_variants='{"720p":6}',
                    access_policy="no_such_policy",
                )
            )
            await db.commit()
        original = vars(fd)["async_session"]
        vars(fd)["async_session"] = lambda: _session_ctx(Session)
        try:
            entry, decision = await fd._evaluate_access("as-99999", 777)
        finally:
            vars(fd)["async_session"] = original
        await engine.dispose()
        return entry, decision

    entry, decision = asyncio.run(_flow())
    assert entry is not None and entry.tezkino_id == "as-99999"
    assert decision is not None
    assert decision.allow is False
    assert decision.reason == "unknown_policy"
