"""Joining the gate channel must resume the film the viewer was blocked on (ADR-023 #6/#7).

The gate's structural problem: passing it requires LEAVING the product. The viewer is in the Mini App, taps
play, is told to join a channel, and switches to Telegram — by the time they are a member, the screen that
knew what they wanted is gone. All ten Uzbek competitor bots captured on 2026-07-20 make them start over.

Two pieces close that: `gate_intent` remembers the blocked film server-side (a callback payload cannot carry
it — the return trip arrives as a membership update, not a button press), and `gate_watch` listens for the
join and delivers unprompted.

These pin the properties that make it safe to send an unsolicited message:
  * it fires only for the gate channel, only for a viewer with a pending intent;
  * it fires ONCE — a rejoin or a duplicate update must not re-send (a blocked bot is the funnel's most
    expensive outcome);
  * a stale intent is dropped rather than resumed — sending the wrong film reads as malfunction;
  * every failure path stays quiet, because this is a courtesy message, not the gate itself.
"""

import asyncio
from typing import Any
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.modules.access_entitlement.infrastructure import gate_intent
from app.infrastructure.database import Base
from app.infrastructure.models import GateIntent
from app.presentation.bot import film_delivery, gate_watch
from app.shared.time_utils import utcnow

VIEWER = 5551234
CHANNEL = -1001999888777
FILM = "merlin-65"


@pytest.fixture
def Session():
    async def _make():
        engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    engine, maker = asyncio.run(_make())
    yield maker
    asyncio.run(engine.dispose())


def _rows(Session):
    async def _go():
        async with Session() as s:
            return (await s.execute(select(GateIntent))).scalars().all()

    return asyncio.run(_go())


# ─────────────────────────────── the memory ───────────────────────────────


def test_remember_then_consume_returns_the_film(Session):
    async def _go():
        async with Session() as s:
            await gate_intent.remember(s, VIEWER, FILM)
        async with Session() as s:
            return await gate_intent.consume(s, VIEWER)

    assert asyncio.run(_go()) == FILM


def test_consume_is_once_only(Session):
    """A rejoin, or Telegram re-sending the update, must not re-deliver."""

    async def _go():
        async with Session() as s:
            await gate_intent.remember(s, VIEWER, FILM)
        async with Session() as s:
            first = await gate_intent.consume(s, VIEWER)
        async with Session() as s:
            second = await gate_intent.consume(s, VIEWER)
        return first, second

    first, second = asyncio.run(_go())
    assert first == FILM
    assert second is None, "the same film would be sent twice — that reads as spam"
    assert _rows(Session) == []


def test_newer_intent_replaces_older(Session):
    """Only the LAST blocked film matters — resuming a film they moved on from is worse than none."""

    async def _go():
        async with Session() as s:
            await gate_intent.remember(s, VIEWER, "old-film")
            await gate_intent.remember(s, VIEWER, "new-film")
        async with Session() as s:
            return await gate_intent.consume(s, VIEWER)

    assert asyncio.run(_go()) == "new-film"
    assert _rows(Session) == []


def test_stale_intent_is_dropped_not_resumed(Session):
    async def _go():
        async with Session() as s:
            await gate_intent.remember(s, VIEWER, FILM)
        async with Session() as s:
            row = (await s.execute(select(GateIntent))).scalar_one()
            row.created_at = utcnow() - gate_intent.INTENT_TTL - timedelta(minutes=1)
            await s.commit()
        async with Session() as s:
            return await gate_intent.consume(s, VIEWER)

    assert asyncio.run(_go()) is None
    assert _rows(Session) == [], "an expired intent must also be cleared, not left to accumulate"


def test_anonymous_viewer_is_not_remembered(Session):
    """No telegram_id means nobody to deliver to later — storing it would just be litter."""

    async def _go():
        async with Session() as s:
            return await gate_intent.remember(s, None, FILM)

    assert asyncio.run(_go()) is False
    assert _rows(Session) == []


def test_purge_removes_only_expired(Session):
    async def _go():
        async with Session() as s:
            await gate_intent.remember(s, VIEWER, FILM)
            await gate_intent.remember(s, VIEWER + 1, "other")
        async with Session() as s:
            row = (await s.execute(select(GateIntent).where(GateIntent.telegram_id == VIEWER))).scalar_one()
            row.created_at = utcnow() - gate_intent.INTENT_TTL - timedelta(hours=1)
            await s.commit()
        async with Session() as s:
            return await gate_intent.purge_expired(s)

    assert asyncio.run(_go()) == 1
    assert [r.telegram_id for r in _rows(Session)] == [VIEWER + 1]


# ─────────────────────────────── the delivery ───────────────────────────────


class _FakeBot:
    def __init__(self):
        self.sent: list[tuple[Any, ...]] = []

    async def send_message(self, chat_id, text, **kwargs):
        self.sent.append((chat_id, text, kwargs.get("reply_markup")))


def _join_event(user_id=VIEWER, chat_id=CHANNEL, is_bot=False):
    return SimpleNamespace(
        chat=SimpleNamespace(id=chat_id),
        new_chat_member=SimpleNamespace(user=SimpleNamespace(id=user_id, is_bot=is_bot)),
    )


@pytest.fixture
def wired(monkeypatch, Session):
    """Bind the handler to the test store and stub the pieces that reach outside it."""
    monkeypatch.setattr(gate_watch, "async_session", Session)
    monkeypatch.setattr(gate_watch.settings, "entitlement_channel_id", CHANNEL)
    monkeypatch.setattr(gate_watch.settings, "cinema_base_url", "https://cinema.example")

    async def _locale(_tid):
        return "uz"

    monkeypatch.setattr(gate_watch, "resolve_user_locale", _locale)

    async def _url(ref):
        return "https://cinema.example/code/42", "Merlin"

    monkeypatch.setattr(gate_watch, "_title_url", _url)

    # The resume's own admission and copy need the real database and Telegram: out of scope here. These tests cover
    # the join; the resume answers LINK_ONLY, which is the cinema-link message they assert.
    async def _link_only(bot, telegram_id, ref):
        return film_delivery.ResumeOutcome.LINK_ONLY

    monkeypatch.setattr(film_delivery, "resume_film_after_gate", _link_only)
    return Session


def test_join_delivers_the_remembered_film(wired):
    async def _seed():
        async with wired() as s:
            await gate_intent.remember(s, VIEWER, FILM)

    asyncio.run(_seed())

    bot = _FakeBot()
    asyncio.run(gate_watch.on_channel_join(_join_event(), bot))

    assert len(bot.sent) == 1, "the viewer joined with a pending film and got nothing"
    chat_id, text, markup = bot.sent[0]
    assert chat_id == VIEWER
    assert "Merlin" in text
    assert markup is not None, "no way to actually open the film"
    assert _rows(wired) == [], "the intent was not consumed — a rejoin would re-send"


def test_join_without_intent_stays_quiet(wired):
    bot = _FakeBot()
    asyncio.run(gate_watch.on_channel_join(_join_event(), bot))
    assert bot.sent == [], "unsolicited message to someone who was never blocked"


def test_other_chat_is_ignored(wired):
    """The bot may administer several chats (storage channel, test groups); only a GATE chat resumes.

    Consuming the intent elsewhere would silently burn it, so the viewer's LATER join to the real gate would
    deliver nothing — the exact failure this feature exists to prevent. Since ADR-023 #5 "gate chat" means the
    own channel OR a sold partner slot, which is why `record_join` returning False is part of the test.
    """

    async def _seed():
        async with wired() as s:
            await gate_intent.remember(s, VIEWER, FILM)

    asyncio.run(_seed())

    bot = _FakeBot()
    asyncio.run(gate_watch.on_channel_join(_join_event(chat_id=-100123), bot))

    assert bot.sent == []
    assert len(_rows(wired)) == 1, "an unrelated join consumed the intent"


def test_bot_joins_are_ignored(wired):
    async def _seed():
        async with wired() as s:
            await gate_intent.remember(s, VIEWER, FILM)

    asyncio.run(_seed())
    bot = _FakeBot()
    asyncio.run(gate_watch.on_channel_join(_join_event(is_bot=True), bot))
    assert bot.sent == []


def test_send_failure_is_swallowed(wired):
    """Blocked bot / never-started-the-bot must not raise — this is a courtesy, not the gate."""

    async def _seed():
        async with wired() as s:
            await gate_intent.remember(s, VIEWER, FILM)

    asyncio.run(_seed())

    class _Blocked(_FakeBot):
        async def send_message(self, *a, **k):
            raise RuntimeError("Forbidden: bot was blocked by the user")

    asyncio.run(gate_watch.on_channel_join(_join_event(), _Blocked()))  # must not raise


# ─────────────────────────────── multi-slot completion (review fix) ───────────────────────────────


def test_first_of_three_joins_does_not_resume(wired, monkeypatch):
    """Joining ONE assigned slot must stay quiet.

    The viewer is asked to join up to three, each arriving as its own chat_member update. Announcing "your
    film is ready" after the first hands them a link the gate will still refuse — worse than silence, because
    it teaches them the bot lies. Found by adversarial review; the original code consumed on the first join.
    """
    from app.modules.access_entitlement.infrastructure import gate_slots
    from app.infrastructure.models import GateSlot

    async def _seed():
        async with wired() as s:
            for i in range(3):
                s.add(GateSlot(chat_id=-200 - i, title=f"P{i}", invite_url="u"))
            await s.commit()
            await gate_intent.remember(s, VIEWER, FILM)

    asyncio.run(_seed())

    async def _assigned(db, tid, limit=3):
        async with wired() as s:
            return await gate_slots.active_slots(s)

    monkeypatch.setattr(gate_slots, "slots_for_viewer", _assigned)

    async def _not_yet(chat_id, telegram_id):
        return False  # the configured channel is still owed: its live check says not a member

    monkeypatch.setattr(gate_watch, "watch_membership", _not_yet)

    bot = _FakeBot()
    asyncio.run(gate_watch.on_channel_join(_join_event(chat_id=-200), bot))
    assert bot.sent == [], "resumed after one of three joins — the gate would still refuse"
    assert len(_rows(wired)) == 1, "the intent was consumed before the viewer could actually watch"


def test_last_of_three_joins_resumes(wired, monkeypatch):
    from app.modules.access_entitlement.infrastructure import gate_slots
    from app.infrastructure.models import GateSlot

    async def _seed():
        async with wired() as s:
            for i in range(3):
                s.add(GateSlot(chat_id=-200 - i, title=f"P{i}", invite_url="u"))
            await s.commit()
            await gate_intent.remember(s, VIEWER, FILM)

    asyncio.run(_seed())

    async def _assigned(db, tid, limit=3):
        async with wired() as s:
            return await gate_slots.active_slots(s)

    monkeypatch.setattr(gate_slots, "slots_for_viewer", _assigned)

    bot = _FakeBot()
    # The configured channel is required too (owner 2026-12-10): it is joined first, then the three partner slots.
    # The live membership check for earlier joins is stubbed with the chats this viewer has actually joined.
    joined: set[int] = set()

    async def _member(chat_id, telegram_id):
        return chat_id in joined

    monkeypatch.setattr(gate_watch, "watch_membership", _member)
    for chat in (CHANNEL, -200, -201, -202):
        joined.add(chat)
        asyncio.run(gate_watch.on_channel_join(_join_event(chat_id=chat), bot))

    assert len(bot.sent) == 1, f"expected exactly one resume after the final join, got {len(bot.sent)}"
    assert _rows(wired) == []
