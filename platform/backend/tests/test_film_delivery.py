"""film_delivery unit tests (mocked copy_message)."""

import asyncio
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock

from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.infrastructure.database import Base
from app.infrastructure.models import PublicTitle
from app.presentation.bot import film_delivery as fd
from app.presentation.bot.i18n import t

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
    import app.presentation.bot.film_delivery as mod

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


def test_film_copy_only_after_allowed_decision(monkeypatch):
    """Any non-allowed decision returns to the cinema button; the copy runs only for an allowed decision."""
    from app.entitlement import Decision, RequiredAction

    class _Msg:
        bot = MagicMock()
        chat = MagicMock(id=1)
        from_user = MagicMock(id=2)
        answer = AsyncMock()

    entry = MagicMock(source_type="telegram", access_policy="free_public", title="t")
    monkeypatch.setattr(fd, "get_watchable_public_title", AsyncMock(return_value=entry))
    monkeypatch.setattr(fd, "resolve_tezkino_id", AsyncMock(return_value="as-1"))
    monkeypatch.setattr(fd, "normalize_quality_label", lambda q: "720p")
    copy = AsyncMock(return_value=True)
    monkeypatch.setattr(fd, "copy_film_to_chat", copy)

    cases = {
        "premium": Decision.denied("premium_required", RequiredAction.PREMIUM_REQUIRED),
        "purchase": Decision.denied("purchase_required", RequiredAction.PURCHASE_REQUIRED),
        "unknown": Decision.denied("unknown_policy"),
    }
    for name, decision in cases.items():
        copy.reset_mock()
        monkeypatch.setattr(fd, "_evaluate_access", AsyncMock(return_value=(entry, decision)))
        assert asyncio.run(fd.deliver_film_copy(cast(Message, _Msg()), "T", 1, "telegram")) is False, name
        copy.assert_not_called()

    # A cooldown is not a cinema fallback: the viewer gets the wait text, and the copy does not run.
    copy.reset_mock()
    msg = _Msg()
    msg.answer.reset_mock()
    monkeypatch.setattr(fd, "_evaluate_access", AsyncMock(return_value=(entry, Decision.throttled(6))))
    assert asyncio.run(fd.deliver_film_copy(cast(Message, msg), "T", 1, "telegram")) is True
    msg.answer.assert_awaited_once_with(t("film.gate_wait", seconds=6))
    copy.assert_not_called()

    copy.reset_mock()
    monkeypatch.setattr(fd, "_evaluate_access", AsyncMock(return_value=(entry, Decision.allowed())))
    assert asyncio.run(fd.deliver_film_copy(cast(Message, _Msg()), "T", 1, "telegram")) is True
    copy.assert_awaited_once()


def test_join_and_login_replies_are_unchanged(monkeypatch):
    from app.entitlement import Decision, RequiredAction

    answers: list[str] = []

    class _Msg:
        bot = MagicMock()
        chat = MagicMock(id=1)
        from_user = MagicMock(id=2)

        async def answer(self, text, **kwargs):
            answers.append(text)

    entry = MagicMock(source_type="telegram", access_policy="free_public", title="t")
    monkeypatch.setattr(fd, "get_watchable_public_title", AsyncMock(return_value=entry))
    monkeypatch.setattr(fd, "resolve_tezkino_id", AsyncMock(return_value="as-1"))
    monkeypatch.setattr(fd, "normalize_quality_label", lambda q: "720p")
    copy = AsyncMock(return_value=True)
    monkeypatch.setattr(fd, "copy_film_to_chat", copy)
    monkeypatch.setattr(fd, "gate_intent", MagicMock(remember=AsyncMock()))

    monkeypatch.setattr(
        fd, "_evaluate_access", AsyncMock(return_value=(entry, Decision.denied("join", RequiredAction.JOIN_CHANNEL)))
    )
    assert asyncio.run(fd.deliver_film_copy(cast(Message, _Msg()), "T", 1, "telegram")) is True
    monkeypatch.setattr(
        fd, "_evaluate_access", AsyncMock(return_value=(entry, Decision.denied("login", RequiredAction.LOGIN)))
    )
    assert asyncio.run(fd.deliver_film_copy(cast(Message, _Msg()), "T", 1, "telegram")) is True
    assert len(answers) == 2
    copy.assert_not_called()


def test_channel_gated_copy_is_refused_without_membership(monkeypatch):
    """Real channel gate and rate limiter (clock injected): a title behind the channel gate is not copied to a non-member."""
    from app.entitlement import (
        AccessPolicy,
        ChannelMembershipGate,
        EntitlementService,
        FreePublicGate,
        MembershipRateLimiter,
    )

    now = [1000.0]
    is_member = AsyncMock(return_value=False)
    gate = ChannelMembershipGate(
        channel_id=-1001,
        is_member=is_member,
        rate_limiter=MembershipRateLimiter(min_interval=6, clock=lambda: now[0]),
    )
    service = EntitlementService(gates={AccessPolicy.CHANNEL_GATED: gate, AccessPolicy.FREE_PUBLIC: FreePublicGate()})

    class _Msg:
        bot = MagicMock()
        chat = MagicMock(id=1)
        from_user = MagicMock(id=2)
        answer = AsyncMock()

    entry = MagicMock(source_type="telegram", access_policy="channel_gated", title="t")
    copy = AsyncMock(return_value=True)

    class _Ctx:
        async def __aenter__(self):
            return None

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(fd, "entitlement_service", service)
    monkeypatch.setattr(fd, "get_public_title", AsyncMock(return_value=entry))
    monkeypatch.setattr(fd, "get_watchable_public_title", AsyncMock(return_value=entry))
    monkeypatch.setattr(fd, "resolve_tezkino_id", AsyncMock(return_value="as-1"))
    monkeypatch.setattr(fd, "normalize_quality_label", lambda q: "720p")
    monkeypatch.setattr(fd, "copy_film_to_chat", copy)
    monkeypatch.setattr(fd, "gate_intent", MagicMock(remember=AsyncMock()))
    monkeypatch.setattr(fd, "async_session", lambda: _Ctx())

    first = asyncio.run(fd.deliver_film_copy(cast(Message, _Msg()), "T", 1, "telegram"))
    now[0] += 1.0
    msg = _Msg()
    second = asyncio.run(fd.deliver_film_copy(cast(Message, msg), "T", 1, "telegram"))
    copy.assert_not_called()
    # Inside the cooldown the viewer gets the wait text (not the join prompt, not the cinema fallback).
    assert first is True and second is True
    last = msg.answer.await_args
    assert last is not None
    assert last.args[0] == t("film.gate_wait", seconds=5)  # the last reply is the wait text
