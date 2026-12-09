"""Partner gate under change (owner decisions 0008.125 / 0008.126).

Four cases the gate must get right while the world moves under it:
1. the bot loses its rights in a slot chat: only an explicit answer switches the slot off, admins hear once,
   billing rows are untouched, and the configured channel is never removed;
2. Telegram cannot answer the membership check: the viewer gets a retry text, never "not a member";
3. slots end or are sold while a viewer is in the middle: the list is re-read on every check;
4. a viewer who has just joined and re-taps gets a fresh check, not the cooldown of the previous answer.
"""

import asyncio
from types import SimpleNamespace
from typing import Any, cast

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError, TelegramRetryAfter
from aiogram.methods import GetChatMember
from unittest.mock import AsyncMock

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.modules.access_entitlement.infrastructure import gate_intent
from app.modules.access_entitlement.infrastructure import gate_slots
from app.modules.access_entitlement.domain.entitlement import (
    AccessPolicy,
    Decision,
    EntitlementContext,
    RequiredAction,
    ViewerIdentity,
)
from app.modules.access_entitlement.application.entitlement import MembershipRateLimiter
from app.modules.access_entitlement.application.entitlement import ChannelMembershipGate
from app.composition.access import gate_channels_for
from app.modules.access_entitlement.domain.gate_slots import GateChannel
from app.infrastructure.database import Base
from app.infrastructure.models import GateSlot, GateSlotJoin
from app.presentation.bot import film_delivery as fd
from app.presentation.bot import gate_slot_health as health
from app.presentation.bot import gate_watch as gw
from app.presentation.bot.i18n import t

OWN = -100_900
SLOT = -100_001
OTHER = -100_002
TID = 4242
ADMINS = "11,22"


@pytest.fixture
def Session() -> Any:
    async def _make() -> Any:
        engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    engine, maker = asyncio.run(_make())
    yield maker
    asyncio.run(engine.dispose())


@pytest.fixture
def settings_for_gate(monkeypatch: pytest.MonkeyPatch, Session: Any) -> None:
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "entitlement_channel_id", OWN)
    monkeypatch.setattr(settings, "entitlement_channel_url", "https://t.me/+own")
    monkeypatch.setattr(settings, "bot_admin_ids_str", ADMINS)
    monkeypatch.setattr(health, "async_session", Session)  # the slot rows live in the test store


class FakeBot:
    """`get_chat_member` answers with `status` or raises `exc`; `send_message` records what the admins/viewer get."""

    id = 999

    def __init__(self, status: str = "administrator", exc: Exception | None = None) -> None:
        self.status = status
        self.exc = exc
        self.sent: list[tuple[int, str]] = []

    async def get_chat_member(self, chat_id: int, user_id: int) -> Any:
        if self.exc is not None:
            raise self.exc
        return SimpleNamespace(status=self.status)

    async def send_message(self, chat_id: int, text: str, **_k: Any) -> None:
        self.sent.append((chat_id, text))


def _tg_error(cls: type, **kw: Any) -> Any:
    method = GetChatMember(chat_id=1, user_id=1)
    if cls is TelegramRetryAfter:
        return cls(method=method, message="flood", retry_after=5)
    return cls(method=method, message=kw.get("message", "x"))


def _add_slot(Session: Any, chat_id: int = SLOT, title: str = "Partner A") -> None:
    async def _go() -> None:
        async with Session() as s:
            s.add(GateSlot(chat_id=chat_id, title=title, invite_url=f"https://t.me/+{chat_id}"))
            await s.commit()

    asyncio.run(_go())


def _slot_row(Session: Any, chat_id: int = SLOT) -> Any:
    async def _go() -> Any:
        async with Session() as s:
            return (await s.execute(select(GateSlot).where(GateSlot.chat_id == chat_id))).scalar_one()

    return asyncio.run(_go())


def _required(Session: Any) -> list[int]:
    async def _go() -> list[int]:
        async with Session() as s:
            return [c.chat_id for c in await gate_channels_for(s, TID)]

    return asyncio.run(_go())


def _admin_notices(bot: FakeBot) -> list[str]:
    return [text for chat_id, text in bot.sent if str(chat_id) in ADMINS.split(",")]


def _slot_notices(bot: FakeBot) -> list[str]:
    return [text for text in _admin_notices(bot) if text.startswith("⚠️ «Partner A")]


# ── 1. rights lost in a slot chat ────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("status", ["left", "kicked", "member"])
def test_explicit_no_rights_status_switches_the_slot_off_and_tells_the_admins(
    Session: Any, settings_for_gate: None, status: str
) -> None:
    _add_slot(Session)
    bot = FakeBot(status=status)
    asyncio.run(health.check_rights_on_startup(cast(Any, bot)))
    assert _slot_row(Session).is_active is False
    assert _slot_notices(bot) == [t("gate.slot_lost", title="Partner A")] * 2  # one message per admin


def test_the_admins_hear_about_a_slot_once_not_on_every_check(Session: Any, settings_for_gate: None) -> None:
    _add_slot(Session)
    bot = FakeBot(status="left")
    asyncio.run(health.check_rights_on_startup(cast(Any, bot)))
    asyncio.run(health.check_rights_on_startup(cast(Any, bot)))
    assert _slot_notices(bot) == [t("gate.slot_lost", title="Partner A")] * 2


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(lambda: _tg_error(TelegramForbiddenError, message="bot was kicked"), id="forbidden-kicked"),
        pytest.param(lambda: _tg_error(TelegramBadRequest, message="Bad Request: chat not found"), id="chat-not-found"),
    ],
)
def test_explicit_no_access_errors_switch_the_slot_off(Session: Any, settings_for_gate: None, error: Any) -> None:
    _add_slot(Session)
    asyncio.run(health.check_rights_on_startup(cast(Any, FakeBot(exc=error()))))
    assert _slot_row(Session).is_active is False


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(lambda: _tg_error(TelegramNetworkError, message="connection reset"), id="network"),
        pytest.param(lambda: _tg_error(TelegramRetryAfter), id="flood-wait"),
        pytest.param(lambda: TimeoutError("slow telegram"), id="timeout"),
        pytest.param(lambda: _tg_error(TelegramBadRequest, message="Bad Request: message is too long"), id="other-400"),
    ],
)
def test_an_undecided_answer_never_switches_a_slot_off(Session: Any, settings_for_gate: None, error: Any) -> None:
    _add_slot(Session)
    bot = FakeBot(exc=error())
    asyncio.run(health.check_rights_on_startup(cast(Any, bot)))
    assert _slot_row(Session).is_active is True
    assert bot.sent == []


def test_an_administrator_keeps_the_slot(Session: Any, settings_for_gate: None) -> None:
    _add_slot(Session)
    bot = FakeBot(status="administrator")
    asyncio.run(health.check_rights_on_startup(cast(Any, bot)))
    assert _slot_row(Session).is_active is True
    assert bot.sent == []


def test_billing_rows_are_untouched_and_readmin_brings_the_slot_back(Session: Any, settings_for_gate: None) -> None:
    _add_slot(Session)

    async def _joined() -> None:
        async with Session() as s:
            await gate_slots.record_join(s, SLOT, TID)

    asyncio.run(_joined())
    asyncio.run(health.check_rights_on_startup(cast(Any, FakeBot(status="left"))))

    async def _billing() -> tuple[int, int]:
        async with Session() as s:
            joins = len((await s.execute(select(GateSlotJoin))).scalars().all())
            slot = (await s.execute(select(GateSlot).where(GateSlot.chat_id == SLOT))).scalar_one()
            return joins, slot.joins_count

    assert asyncio.run(_billing()) == (1, 1)
    assert _required(Session) == [OWN]  # off the list while the rights are missing

    async def _readmin() -> None:
        async with Session() as s:
            row = (await s.execute(select(GateSlot).where(GateSlot.chat_id == SLOT))).scalar_one()
            row.is_active = True
            await s.commit()

    asyncio.run(_readmin())
    assert SLOT in _required(Session)


def test_the_configured_channel_is_never_removed_only_the_admins_are_told(
    Session: Any, settings_for_gate: None
) -> None:
    bot = FakeBot(status="left")
    asyncio.run(health.handle_rights_lost(cast(Any, bot), OWN))
    assert t("gate.own_channel_lost", chat_id=OWN) in _admin_notices(bot)
    assert _required(Session) == [OWN]  # still required: gate stays fail-closed until the rights are back


def test_my_chat_member_for_the_bot_switches_the_slot_off(Session: Any, settings_for_gate: None) -> None:
    _add_slot(Session)
    bot = FakeBot()
    event = SimpleNamespace(
        chat=SimpleNamespace(id=SLOT),
        new_chat_member=SimpleNamespace(user=SimpleNamespace(id=bot.id), status="left"),
    )
    asyncio.run(health.on_bot_rights_changed(event, cast(Any, bot)))
    assert _slot_row(Session).is_active is False


def test_my_chat_member_for_someone_else_or_an_admin_change_is_ignored(Session: Any, settings_for_gate: None) -> None:
    _add_slot(Session)
    bot = FakeBot()
    someone = SimpleNamespace(
        chat=SimpleNamespace(id=SLOT),
        new_chat_member=SimpleNamespace(user=SimpleNamespace(id=5), status="left"),
    )
    promoted = SimpleNamespace(
        chat=SimpleNamespace(id=SLOT),
        new_chat_member=SimpleNamespace(user=SimpleNamespace(id=bot.id), status="administrator"),
    )
    asyncio.run(health.on_bot_rights_changed(someone, cast(Any, bot)))
    asyncio.run(health.on_bot_rights_changed(promoted, cast(Any, bot)))
    assert _slot_row(Session).is_active is True


# ── 3. slots end or are sold mid-process ─────────────────────────────────────────────────────────────────────────────


def test_a_slot_that_ended_is_no_longer_required(Session: Any, settings_for_gate: None) -> None:
    _add_slot(Session)
    assert SLOT in _required(Session)

    async def _end() -> None:
        async with Session() as s:
            row = (await s.execute(select(GateSlot))).scalar_one()
            row.is_active = False
            await s.commit()

    asyncio.run(_end())
    assert SLOT not in _required(Session)  # the next check reads the list again


def test_a_slot_sold_in_the_middle_is_required_on_the_next_check(Session: Any, settings_for_gate: None) -> None:
    assert _required(Session) == [OWN]
    _add_slot(Session, chat_id=OTHER, title="New partner")
    assert _required(Session) == [OWN, OTHER]


def test_a_deny_lists_every_remaining_chat_so_the_viewer_is_never_left_without_a_button(
    Session: Any, settings_for_gate: None
) -> None:
    _add_slot(Session, chat_id=SLOT, title="Partner A")
    _add_slot(Session, chat_id=OTHER, title="Partner B")
    channels = asyncio.run(_channels(Session))
    markup = fd._gate_markup(channels).as_markup().inline_keyboard
    assert [row[0].text for row in markup] == [t("btn.join_channel"), "Partner A", "Partner B"]


async def _channels(Session: Any) -> list[GateChannel]:
    async with Session() as s:
        return await gate_channels_for(s, TID)


# ── 2. Telegram cannot answer ────────────────────────────────────────────────────────────────────────────────────────


def test_a_failed_membership_check_is_not_reported_as_not_a_member() -> None:
    decision = Decision.denied("membership_check_failed", RequiredAction.JOIN_CHANNEL)
    assert fd._check_unavailable_text(decision) == t("film.gate_check_unavailable")


def test_a_cooldown_gets_a_wait_text_with_the_seconds() -> None:
    assert fd._check_unavailable_text(Decision.throttled(7)) == t("film.gate_wait", seconds=7)


def test_a_real_not_a_member_still_gets_the_join_flow() -> None:
    assert fd._check_unavailable_text(Decision.denied("not_a_member", RequiredAction.JOIN_CHANNEL)) is None


def test_membership_error_in_the_gate_denies_with_the_check_failed_reason(settings_for_gate: None) -> None:
    async def _boom(channel_id: int, telegram_id: int) -> bool:
        raise RuntimeError("telegram down")

    ctx = EntitlementContext(
        content_id="18390",
        access_policy=AccessPolicy.CHANNEL_GATED,
        viewer=ViewerIdentity(telegram_id=TID),
        required_channels=(OWN,),
    )
    decision = asyncio.run(ChannelMembershipGate(channel_id=None, is_member=_boom).evaluate(ctx))
    assert decision.allow is False
    assert decision.reason == "membership_check_failed"
    assert fd._check_unavailable_text(decision) == t("film.gate_check_unavailable")


@pytest.fixture
def watch(monkeypatch: pytest.MonkeyPatch, Session: Any, settings_for_gate: None) -> dict[str, Any]:
    state: dict[str, Any] = {"joined": set(), "resumes": [], "live_error": False, "sent": []}

    async def _member(chat_id: int, telegram_id: int) -> bool:
        if state["live_error"]:
            raise TimeoutError("telegram slow")
        return chat_id in state["joined"]

    async def _resume(bot: Any, telegram_id: int, ref: str) -> Any:
        state["resumes"].append(ref)
        return fd.ResumeOutcome.DELIVERED

    async def _locale(telegram_id: int) -> str:
        return "uz"

    monkeypatch.setattr(gw, "async_session", Session)
    monkeypatch.setattr(gw, "watch_membership", _member)
    monkeypatch.setattr(gw, "resolve_user_locale", _locale)
    monkeypatch.setattr(fd, "resume_film_after_gate", _resume)
    state["bot"] = FakeBot()
    return state


def _event(chat_id: int) -> Any:
    user = SimpleNamespace(id=TID, is_bot=False)
    return SimpleNamespace(chat=SimpleNamespace(id=chat_id), new_chat_member=SimpleNamespace(user=user))


def _remember(Session: Any) -> None:
    async def _go() -> None:
        async with Session() as s:
            await gate_intent.remember(s, TID, "film-1")

    asyncio.run(_go())


def test_a_join_whose_live_check_fails_gets_the_retry_text_and_the_film_is_not_sent(
    monkeypatch: pytest.MonkeyPatch, Session: Any, watch: dict[str, Any]
) -> None:
    monkeypatch.setattr(gw, "t", lambda key, **kw: key)  # compare keys, not the locale text
    _add_slot(Session)  # the viewer joins the slot; the configured channel is still owed and its live check fails
    _remember(Session)
    watch["live_error"] = True
    asyncio.run(gw.on_channel_join(_event(SLOT), watch["bot"]))
    assert watch["resumes"] == []
    assert [text for _chat, text in watch["bot"].sent] == ["film.gate_check_unavailable"]


# ── 4. a fresh join is never answered from an old cooldown ───────────────────────────────────────────────────────────


def test_the_cooldown_still_applies_without_a_join() -> None:
    now = [0.0]
    limiter = MembershipRateLimiter(min_interval=30, clock=lambda: now[0])
    assert limiter.check(TID) is None
    assert limiter.check(TID) is not None  # a second tap is still throttled (unchanged behaviour)


def test_reset_after_a_join_makes_the_next_check_fresh() -> None:
    now = [0.0]
    limiter = MembershipRateLimiter(min_interval=30, clock=lambda: now[0])
    assert limiter.check(TID) is None
    limiter.reset(TID)
    assert limiter.check(TID) is None


def test_a_join_then_an_immediate_retry_sees_the_new_membership(
    monkeypatch: pytest.MonkeyPatch, Session: Any, watch: dict[str, Any], settings_for_gate: None
) -> None:
    from app.modules.access_entitlement.application import entitlement

    limiter = MembershipRateLimiter(min_interval=300)
    monkeypatch.setattr(entitlement, "membership_rate_limiter", limiter)
    monkeypatch.setattr(gw, "membership_rate_limiter", limiter)
    members = {OWN: False}

    async def _check(chat_id: int, telegram_id: int) -> bool:
        return members.get(chat_id, False)

    gate = ChannelMembershipGate(channel_id=OWN, is_member=_check, rate_limiter=limiter)
    ctx = EntitlementContext(
        content_id="18390", access_policy=AccessPolicy.CHANNEL_GATED, viewer=ViewerIdentity(telegram_id=TID)
    )
    first = asyncio.run(gate.evaluate(ctx))
    assert first.reason == "not_a_member"
    assert asyncio.run(gate.evaluate(ctx)).reason == "rate_limited"  # the immediate re-tap is throttled

    members[OWN] = True
    watch["joined"].add(OWN)
    asyncio.run(gw.on_channel_join(_event(OWN), watch["bot"]))
    assert asyncio.run(gate.evaluate(ctx)).allow is True


# ── the configured channel always has a name and a link (bot and site use the same list) ─────────────────────────────


@pytest.mark.parametrize(
    ("url", "expected_title", "expected_url"),
    [
        ("https://t.me/tezkinotop", "@tezkinotop", "https://t.me/tezkinotop"),
        ("https://t.me/+inviteABC", "Kanal", "https://t.me/+inviteABC"),
        ("", "@tezkinotop", "https://t.me/tezkinotop"),  # empty URL: the bot's fallback link, never a blank button
    ],
    ids=["public-name", "invite-link", "empty-url"],
)
def test_the_configured_channel_gets_a_name_and_a_link(
    Session: Any,
    settings_for_gate: None,
    monkeypatch: pytest.MonkeyPatch,
    url: str,
    expected_title: str,
    expected_url: str,
) -> None:
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "entitlement_channel_url", url)
    _add_slot(Session)
    _add_slot(Session, chat_id=OTHER, title="Partner B")
    own = _channels_now(Session)[0]
    assert own.chat_id == OWN
    assert (own.title, own.url) == (expected_title, expected_url)
    for channel in _channels_now(Session):
        assert channel.title.strip() and channel.url.strip()


def _channels_now(Session: Any) -> list[GateChannel]:
    return asyncio.run(_channels(Session))


# ── join: every other chat is checked live; nothing is trusted from the billing table ─────────────────────────────────


def test_a_viewer_who_left_an_earlier_chat_is_not_resumed(
    monkeypatch: pytest.MonkeyPatch, Session: Any, watch: dict[str, Any]
) -> None:
    _add_slot(Session)

    async def _billed() -> None:
        async with Session() as s:
            await gate_slots.record_join(s, SLOT, TID)  # joined the slot earlier ...

    asyncio.run(_billed())
    _remember(Session)
    watch["joined"].discard(SLOT)  # ... and has left it since
    asyncio.run(gw.on_channel_join(_event(OWN), watch["bot"]))
    assert watch["resumes"] == []
    assert watch["bot"].sent == []  # the join prompt is not repeated here; the intent stays for the next join

    async def _pending() -> bool:
        async with Session() as s:
            return await gate_intent.peek(s, TID)

    assert asyncio.run(_pending()) is True


def test_every_other_chat_is_checked_live_at_most_three_times(
    monkeypatch: pytest.MonkeyPatch, Session: Any, watch: dict[str, Any]
) -> None:
    _add_slot(Session, chat_id=SLOT, title="A")
    _add_slot(Session, chat_id=OTHER, title="B")
    _add_slot(Session, chat_id=-100_003, title="C")
    _remember(Session)
    calls: list[int] = []

    async def _member(chat_id: int, telegram_id: int) -> bool:
        calls.append(chat_id)
        return True

    monkeypatch.setattr(gw, "watch_membership", _member)
    asyncio.run(gw.on_channel_join(_event(SLOT), watch["bot"]))
    assert sorted(calls) == sorted([OWN, OTHER, -100_003])  # the event chat itself is not re-checked
    assert len(calls) <= 3
    assert watch["resumes"] == ["film-1"]


def test_a_denied_resume_sends_nothing_not_even_the_ready_message(
    monkeypatch: pytest.MonkeyPatch, Session: Any, watch: dict[str, Any]
) -> None:
    _remember(Session)
    watch["joined"].add(OWN)

    async def _denied(bot: Any, telegram_id: int, ref: str) -> Any:
        return fd.ResumeOutcome.DENIED

    monkeypatch.setattr(fd, "resume_film_after_gate", _denied)
    asyncio.run(gw.on_channel_join(_event(OWN), watch["bot"]))
    assert watch["bot"].sent == []


def test_a_link_only_resume_sends_the_cinema_link_message(
    monkeypatch: pytest.MonkeyPatch, Session: Any, watch: dict[str, Any]
) -> None:
    _remember(Session)
    watch["joined"].add(OWN)

    async def _link_only(bot: Any, telegram_id: int, ref: str) -> Any:
        return fd.ResumeOutcome.LINK_ONLY

    monkeypatch.setattr(fd, "resume_film_after_gate", _link_only)
    monkeypatch.setattr(gw, "_title_url", AsyncMock(return_value=("https://cinema.test", None)))
    asyncio.run(gw.on_channel_join(_event(OWN), watch["bot"]))
    assert len(watch["bot"].sent) == 1


def test_a_resume_that_raises_fails_closed(
    monkeypatch: pytest.MonkeyPatch, Session: Any, watch: dict[str, Any]
) -> None:
    _remember(Session)
    watch["joined"].add(OWN)

    async def _boom(bot: Any, telegram_id: int, ref: str) -> Any:
        raise RuntimeError("db down")

    monkeypatch.setattr(fd, "resume_film_after_gate", _boom)
    asyncio.run(gw.on_channel_join(_event(OWN), watch["bot"]))
    assert watch["bot"].sent == []


@pytest.mark.parametrize(
    ("decision", "expected_alert"),
    [
        pytest.param(Decision.throttled(9), "wait", id="cooldown-shows-wait-text"),
        pytest.param(
            Decision.denied("membership_check_failed", RequiredAction.JOIN_CHANNEL), "unavailable", id="check-failed"
        ),
        pytest.param(Decision.denied("not_a_member", RequiredAction.JOIN_CHANNEL), "gate", id="real-not-member"),
    ],
)
def test_quality_pick_uses_the_same_wait_and_check_failed_texts(
    monkeypatch: pytest.MonkeyPatch, decision: Decision, expected_alert: str
) -> None:
    entry = SimpleNamespace(source_type="telegram", access_policy="channel_gated", title="Film")
    monkeypatch.setattr(fd, "get_watchable_public_title", AsyncMock(return_value=entry))
    monkeypatch.setattr(fd, "async_session", lambda: _NullSession())
    monkeypatch.setattr(fd, "_evaluate_access", AsyncMock(return_value=(entry, decision)))
    callback = SimpleNamespace(
        data="fq:as-1:720p",
        from_user=SimpleNamespace(id=TID),
        message=SimpleNamespace(bot=None, chat=SimpleNamespace(id=TID)),
        answer=AsyncMock(),
    )
    asyncio.run(fd.on_quality_pick(cast(Any, callback)))
    expected = {
        "wait": t("film.gate_wait", seconds=9),
        "unavailable": t("film.gate_check_unavailable"),
        "gate": t("film.gate_required"),
    }[expected_alert]
    callback.answer.assert_awaited_once_with(expected, show_alert=True)


class _NullSession:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *exc: object) -> bool:
        return False
