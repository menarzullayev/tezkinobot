"""Partner gate, own channel included (owner decisions 2026-12-10).

A CHANNEL_GATED title releases the film only after the viewer is a member of every chat in `required_gate_channels`:
the configured channel (ENTITLEMENT_CHANNEL_ID, when set) and the viewer's sold slots (at most three). The bot and the
site use the same list, so for the same viewer they must ask for the same chats.
"""

import asyncio
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi import HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import gate_intent, gate_slots
from app.entitlement import (
    AccessPolicy,
    ChannelMembershipGate,
    Decision,
    EntitlementService,
    FreePublicGate,
    RequiredAction,
)
from app.infrastructure.database import Base
from app.infrastructure.models import GateSlot, PublicTitle
from app.presentation.api import public_stream as ps
from app.presentation.bot import film_delivery as fd
from app.presentation.bot import gate_watch as gw

OWN = -100_900
TID = 4242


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
def own(monkeypatch: pytest.MonkeyPatch) -> None:
    """The configured channel: set, with a link."""
    settings = gate_slots.get_settings()
    monkeypatch.setattr(settings, "entitlement_channel_id", OWN)
    monkeypatch.setattr(settings, "entitlement_channel_url", "https://t.me/+own")


def _seed_slots(Session: Any, n: int) -> None:
    async def _go() -> None:
        async with Session() as s:
            for i in range(n):
                s.add(GateSlot(chat_id=-100_000 - i, title=f"Partner {i}", invite_url=f"https://t.me/+p{i}"))
            await s.commit()

    asyncio.run(_go())


def _required(Session: Any, telegram_id: int | None) -> list[gate_slots.GateChannel]:
    async def _go() -> list[gate_slots.GateChannel]:
        async with Session() as s:
            return await gate_slots.required_gate_channels(s, telegram_id)

    return asyncio.run(_go())


# ── the shared list ──────────────────────────────────────────────────────────────────────────────────────────────────


def test_nothing_configured_and_nothing_sold_requires_nothing(Session: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gate_slots.get_settings(), "entitlement_channel_id", 0)
    assert _required(Session, TID) == []


def test_configured_channel_alone_is_required(Session: Any, own: None) -> None:
    channels = _required(Session, TID)
    assert [(c.chat_id, c.is_slot, c.url) for c in channels] == [(OWN, False, "https://t.me/+own")]


def test_zero_id_means_not_configured_so_only_partners_are_required(
    Session: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gate_slots.get_settings(), "entitlement_channel_id", 0)
    _seed_slots(Session, 2)
    channels = _required(Session, TID)
    assert len(channels) == 2 and all(c.is_slot for c in channels)


@pytest.mark.parametrize(("sold", "expected_total"), [(1, 2), (3, 4), (5, 4)], ids=["1-slot", "3-slots", "5-slots"])
def test_own_channel_comes_first_then_at_most_three_slots(
    Session: Any, own: None, sold: int, expected_total: int
) -> None:
    _seed_slots(Session, sold)
    channels = _required(Session, TID)
    assert len(channels) == expected_total
    assert channels[0].chat_id == OWN and not channels[0].is_slot
    assert all(c.is_slot for c in channels[1:])


def test_slot_on_the_configured_chat_is_not_repeated(Session: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gate_slots.get_settings(), "entitlement_channel_id", -100_000)
    monkeypatch.setattr(gate_slots.get_settings(), "entitlement_channel_url", "https://t.me/+own")
    _seed_slots(Session, 2)  # the first slot sits on the configured chat id
    channels = _required(Session, TID)
    same = [c for c in channels if c.chat_id == -100_000]
    assert len(same) == 1
    assert same[0].is_slot and same[0].url == "https://t.me/+p0" and same[0].title == "Partner 0"
    assert len(channels) == 2


def test_slot_lookup_failure_falls_back_to_the_configured_channel(
    Session: Any, own: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def _boom(*_a: Any, **_k: Any) -> list[Any]:
        raise RuntimeError("db down")

    monkeypatch.setattr(gate_slots, "slots_for_viewer", _boom)
    channels = _required(Session, TID)
    assert [c.chat_id for c in channels] == [OWN]


# ── the film in the bot ──────────────────────────────────────────────────────────────────────────────────────────────


def test_bot_markup_has_one_button_per_required_chat(own: None) -> None:
    channels = [
        gate_slots.GateChannel(chat_id=OWN, title="", url="https://t.me/+own"),
        gate_slots.GateChannel(chat_id=-100_001, title="Partner A", url="https://t.me/+a", is_slot=True),
        gate_slots.GateChannel(chat_id=-100_002, title="Partner B", url="https://t.me/+b", is_slot=True),
    ]
    rows = fd._gate_markup(channels).as_markup().inline_keyboard
    assert len(rows) == 3
    assert [r[0].url for r in rows] == ["https://t.me/+own", "https://t.me/+a", "https://t.me/+b"]
    assert rows[1][0].text == "Partner A"


def test_bot_markup_for_the_configured_channel_alone_is_unchanged(own: None) -> None:
    channels = [gate_slots.GateChannel(chat_id=OWN, title="", url="https://t.me/+own")]
    rows = fd._gate_markup(channels).as_markup().inline_keyboard
    assert len(rows) == 1 and rows[0][0].url == "https://t.me/+own"


def test_resume_copies_nothing_when_the_viewer_is_not_admitted(Session: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    entry = SimpleNamespace(source_type="telegram", access_policy="channel_gated", title="Film", chat_id=None)
    copied: list[int] = []

    async def _watchable(db: Any, ref: str) -> Any:
        return entry

    async def _copy(bot: Any, *, chat_id: int, entry: Any, quality: Any = None) -> bool:
        copied.append(chat_id)
        return True

    class _Denied:
        async def evaluate(self, ctx: Any) -> Decision:
            return Decision.denied("not_a_member", RequiredAction.JOIN_CHANNEL)

    monkeypatch.setattr(fd, "async_session", Session)
    monkeypatch.setattr(fd, "get_watchable_public_title", _watchable)
    monkeypatch.setattr(fd, "copy_film_to_chat", _copy)
    monkeypatch.setattr(fd, "_watch_service", lambda: _Denied())
    assert asyncio.run(fd.resume_film_after_gate(cast(Any, object()), TID, "ref-1")) is False
    assert copied == []


# ── the join path ────────────────────────────────────────────────────────────────────────────────────────────────────


class _Bot:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send_message(self, chat_id: int, text: str, **_k: Any) -> None:
        self.sent.append(text)


def _event(chat_id: int, user_id: int = TID) -> Any:
    user = SimpleNamespace(id=user_id, is_bot=False)
    return SimpleNamespace(chat=SimpleNamespace(id=chat_id), new_chat_member=SimpleNamespace(user=user))


@pytest.fixture
def watch(monkeypatch: pytest.MonkeyPatch, Session: Any) -> dict[str, Any]:
    """The join path with the database and Telegram replaced: `joined` is what the viewer is a member of."""
    state: dict[str, Any] = {"joined": set(), "resumes": [], "live_error": False}

    async def _member(chat_id: int, telegram_id: int) -> bool:
        if state["live_error"]:
            raise RuntimeError("telegram unavailable")
        return chat_id in state["joined"]

    async def _resume(bot: Any, telegram_id: int, ref: str) -> bool:
        state["resumes"].append(ref)
        return True

    async def _title(ref: str) -> tuple[str, None]:
        return "https://cinema.test", None

    async def _locale(telegram_id: int) -> str:
        return "uz"

    monkeypatch.setattr(gw, "async_session", Session)
    monkeypatch.setattr(gw, "watch_membership", _member)
    monkeypatch.setattr(gw, "_title_url", _title)
    monkeypatch.setattr(gw, "resolve_user_locale", _locale)
    monkeypatch.setattr(fd, "resume_film_after_gate", _resume)
    state["bot"] = _Bot()
    return state


def _remember(Session: Any, ref: str = "film-1") -> None:
    async def _go() -> None:
        async with Session() as s:
            await gate_intent.remember(s, TID, ref)

    asyncio.run(_go())


def _join(watch: dict[str, Any], chat_id: int) -> None:
    watch["joined"].add(chat_id)
    asyncio.run(gw.on_channel_join(_event(chat_id), watch["bot"]))


@pytest.mark.parametrize(
    "order",
    [("own", "a", "b"), ("own", "b", "a"), ("a", "own", "b"), ("a", "b", "own"), ("b", "own", "a"), ("b", "a", "own")],
    ids=lambda o: "-".join(o),
)
def test_film_is_sent_once_whatever_the_join_order(
    Session: Any, own: None, watch: dict[str, Any], order: tuple[str, ...]
) -> None:
    _seed_slots(Session, 2)
    chats = {"own": OWN, "a": -100_000, "b": -100_001}
    _remember(Session)
    for step, name in enumerate(order, start=1):
        _join(watch, chats[name])
        assert len(watch["resumes"]) == (1 if step == len(order) else 0)
    assert watch["resumes"] == ["film-1"]


def test_join_to_a_chat_outside_the_list_does_not_consume_the_intent(
    Session: Any, own: None, watch: dict[str, Any]
) -> None:
    _seed_slots(Session, 1)
    _remember(Session)
    _join(watch, -999_999)  # a storage or test chat the bot administers
    assert watch["resumes"] == []

    async def _still_pending() -> bool:
        async with Session() as s:
            return await gate_intent.peek(s, TID)

    assert asyncio.run(_still_pending()) is True


def test_a_member_who_was_already_inside_is_counted_by_live_membership(
    Session: Any, own: None, watch: dict[str, Any]
) -> None:
    _seed_slots(Session, 1)
    watch["joined"].add(OWN)  # joined the configured channel before the slot was sold; no billing record
    _remember(Session)
    _join(watch, -100_000)  # the partner join completes the set
    assert watch["resumes"] == ["film-1"]


def test_repeat_join_is_billed_once_and_sends_nothing_twice(Session: Any, own: None, watch: dict[str, Any]) -> None:
    _seed_slots(Session, 1)
    _remember(Session)
    _join(watch, OWN)
    _join(watch, -100_000)
    _join(watch, -100_000)  # leave and rejoin: the second join is not a new invoice
    assert watch["resumes"] == ["film-1"]


def test_no_pending_intent_means_billing_only(Session: Any, own: None, watch: dict[str, Any]) -> None:
    _seed_slots(Session, 1)
    _join(watch, -100_000)
    assert watch["resumes"] == []

    async def _billed() -> set[int]:
        async with Session() as s:
            return await gate_slots.joined_chat_ids(s, TID)

    assert asyncio.run(_billed()) == {-100_000}


def test_telegram_error_on_the_live_check_leaves_the_intent_in_place(
    Session: Any, own: None, watch: dict[str, Any]
) -> None:
    _seed_slots(Session, 1)
    _remember(Session)
    watch["live_error"] = True
    _join(watch, OWN)  # the partner has no billing record yet, so the live check is needed and fails
    assert watch["resumes"] == []

    async def _still_pending() -> bool:
        async with Session() as s:
            return await gate_intent.peek(s, TID)

    assert asyncio.run(_still_pending()) is True


# ── the site ─────────────────────────────────────────────────────────────────────────────────────────────────────────


class _Req:
    headers: dict[str, str] = {}


async def _site_ticket(Session: Any, monkeypatch: pytest.MonkeyPatch, member_of: set[int]) -> Any:
    settings = ps.settings
    monkeypatch.setattr(settings, "stream_signing_secret", "test-secret")
    monkeypatch.setattr(settings, "public_stream_base_url", "https://stream.test")

    async def _tid(*_a: Any, **_k: Any) -> int:
        return TID

    async def _member(chat_id: int, telegram_id: int) -> bool:
        return chat_id in member_of

    monkeypatch.setattr(ps, "resolve_verified_telegram_id", _tid)
    monkeypatch.setattr(
        ps,
        "entitlement_service",
        EntitlementService(
            gates={
                AccessPolicy.FREE_PUBLIC: FreePublicGate(),
                AccessPolicy.CHANNEL_GATED: ChannelMembershipGate(is_member=_member),
            }
        ),
    )
    async with Session() as db:
        db.add(PublicTitle(tezkino_id="gated", title="Gated", channel_message_id=1, access_policy="channel_gated"))
        await db.commit()
        try:
            await ps.create_ticket(ps.TicketRequest(id="gated"), cast(Request, _Req()), db)
        except HTTPException as err:
            return err
    return None


def test_site_403_lists_the_configured_channel_and_the_slots(
    Session: Any, own: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_slots(Session, 2)
    err = asyncio.run(_site_ticket(Session, monkeypatch, member_of=set()))
    assert err is not None and err.status_code == 403
    detail = err.detail
    assert detail["required_action"] == "join_channel"
    assert detail["channel_url"] == "https://t.me/+own"  # blocker is the first required chat: the configured channel
    assert [c["url"] for c in detail["channels"]] == ["https://t.me/+own", "https://t.me/+p0", "https://t.me/+p1"]


def test_site_and_bot_ask_for_the_same_chats(Session: Any, own: None, monkeypatch: pytest.MonkeyPatch) -> None:
    _seed_slots(Session, 2)
    err = asyncio.run(_site_ticket(Session, monkeypatch, member_of=set()))
    site_ids = [c["url"] for c in err.detail["channels"]]
    bot_channels = _required(Session, TID)
    assert [c.url for c in bot_channels] == site_ids


def test_site_without_slots_keeps_the_single_channel_response(
    Session: Any, own: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    err = asyncio.run(_site_ticket(Session, monkeypatch, member_of=set()))
    assert set(err.detail) == {"error", "required_action", "channel_url"}
    assert err.detail["channel_url"] == "https://t.me/+own"


def test_site_passes_once_every_required_chat_is_joined(
    Session: Any, own: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_slots(Session, 1)
    err = asyncio.run(_site_ticket(Session, monkeypatch, member_of={OWN, -100_000}))
    assert err is None
