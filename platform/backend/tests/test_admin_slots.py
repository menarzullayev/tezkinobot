"""The gate-slot admin section — the surface that makes the inventory sellable (ADR-023 #5).

Everything the gate needed shipped earlier: rotation, the three-slot exposure cap, per-viewer CPA accounting.
What was missing was a way to actually SELL it — adding a slot meant a manual DB insert, so the feature
existed and the business could not use it.

These pin the properties that make this section safe to hand an operator:

  * adding a slot REFUSES when the bot is not an admin of the channel. Telegram only sends `chat_member` for
    chats we administer, so such a slot would be invoiced zero forever and nothing anywhere would report a
    fault — the failure is silent, which is exactly why the check has to be here and not in a runbook;
  * a slot that has billed cannot be deleted, and the check is re-run at press time — those rows are an
    invoice;
  * every mutating callback re-checks the admin gate (a stale keyboard on a demoted admin must do nothing).
"""

import asyncio
from typing import Any
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.infrastructure.database import Base
from app.infrastructure.models import GateSlot, GateSlotJoin
from app.presentation.bot import i18n
from app.presentation.bot.admin import panel as panel_mod
from app.presentation.bot.admin.sections import slots as slots_section

ADMIN = 1808327630
OUTSIDER = 4242
CHAT = -1001234567890


@pytest.fixture
def Session(monkeypatch):
    async def _make():
        engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    engine, maker = asyncio.run(_make())
    monkeypatch.setattr(slots_section, "async_session", maker)
    monkeypatch.setattr(panel_mod.settings, "bot_admin_ids_str", str(ADMIN))
    yield maker
    asyncio.run(engine.dispose())


class _FakeChat:
    def __init__(self, cid=CHAT, title="Partner kanal"):
        self.id, self.title, self.full_name, self.invite_link = cid, title, None, None


class _FakeBot:
    """A bot that is an administrator of the channel, unless told otherwise."""

    def __init__(self, *, admin_status="administrator", chat=None):
        self._status, self._chat = admin_status, chat or _FakeChat()
        self.created_links = 0

    async def get_chat(self, ref):
        """Honour the handle it was asked for — a fake that always returns the same chat would hide the
        handler resolving the WRONG one, which is the only thing this call has to get right."""
        if self._chat is None:
            raise RuntimeError("chat not found")
        if isinstance(ref, int):
            return _FakeChat(cid=ref, title=self._chat.title)
        return self._chat

    async def get_me(self):
        return SimpleNamespace(id=999)

    async def get_chat_member(self, chat_id, user_id):
        return SimpleNamespace(status=self._status)

    async def create_chat_invite_link(self, chat_id, name=None):
        self.created_links += 1
        return SimpleNamespace(invite_link="https://t.me/+minted")


class _FakeMessage:
    def __init__(self, text=None, bot=None, user_id=ADMIN, forward_chat=None):
        self.text = text
        self.bot = bot or _FakeBot()
        self.from_user = SimpleNamespace(id=user_id)
        self.forward_from_chat = forward_chat
        self.forward_origin = SimpleNamespace(chat=forward_chat) if forward_chat else None
        self.replies: list[str] = []

    async def answer(self, text, **kw):
        self.replies.append(text)
        return SimpleNamespace()


class _FakeState:
    def __init__(self):
        self.state = None
        self.cleared = False

    async def set_state(self, s):
        self.state = s

    async def clear(self):
        self.cleared = True
        self.state = None


class _FakeCallback:
    def __init__(self, data, user_id=ADMIN):
        self.data = data
        self.from_user = SimpleNamespace(id=user_id)
        self.answers: list[tuple[Any, ...]] = []
        self.message = _FakeMessage()

    async def answer(self, text=None, **kw):
        self.answers.append((text, kw.get("show_alert", False)))


def _rows(Session):
    async def _go():
        async with Session() as s:
            return (await s.execute(select(GateSlot))).scalars().all()

    return asyncio.run(_go())


def _uz(fn, *a, **k):
    async def _go():
        token = i18n.set_locale("uz")
        try:
            return await fn(*a, **k)
        finally:
            i18n.reset_locale(token)

    return asyncio.run(_go())


# ─────────────────────────────── the precondition ───────────────────────────────


def test_add_refuses_when_the_bot_is_not_an_admin(Session):
    """THE guard. A slot without bot admin rights earns nothing and reports nothing.

    Telegram sends `chat_member` only for chats the bot administers, so such a slot would be invoiced zero
    forever with no error anywhere — which is why this is refused at creation instead of documented.
    """
    msg = _FakeMessage(text="@partner", bot=_FakeBot(admin_status="member"))
    state = _FakeState()
    _uz(slots_section.add_receive, msg, state)

    assert _rows(Session) == [], "a slot was created that can never be credited"
    assert msg.replies, "the operator was not told why"


def test_add_creates_the_slot_and_mints_our_own_invite(Session):
    """A partner-supplied link can be revoked or capped; ours cannot be pulled from under the gate."""
    bot = _FakeBot()
    msg = _FakeMessage(text="@partner", bot=bot)
    _uz(slots_section.add_receive, msg, _FakeState())

    rows = _rows(Session)
    assert len(rows) == 1
    assert rows[0].chat_id == CHAT
    assert rows[0].invite_url == "https://t.me/+minted"
    assert rows[0].is_active is True
    assert bot.created_links == 1


def test_add_accepts_a_forwarded_post(Session):
    """The only way to reach a PRIVATE channel — a t.me/+hash cannot be resolved by the Bot API."""
    msg = _FakeMessage(text=None, forward_chat=_FakeChat(cid=-100999, title="Yopiq kanal"))
    _uz(slots_section.add_receive, msg, _FakeState())
    assert [r.chat_id for r in _rows(Session)] == [-100999]


def test_private_invite_link_is_rejected_with_guidance(Session):
    msg = _FakeMessage(text="https://t.me/+AbCdEf")
    _uz(slots_section.add_receive, msg, _FakeState())
    assert _rows(Session) == []
    assert msg.replies, "no explanation for a link that cannot work"


def test_adding_an_existing_chat_reactivates_instead_of_duplicating(Session):
    async def _seed():
        async with Session() as s:
            s.add(GateSlot(chat_id=CHAT, title="Old", invite_url="u", is_active=False))
            await s.commit()

    asyncio.run(_seed())
    _uz(slots_section.add_receive, _FakeMessage(text="@partner"), _FakeState())

    rows = _rows(Session)
    assert len(rows) == 1, "a duplicate slot would double-show and double-bill one channel"
    assert rows[0].is_active is True


# ─────────────────────────────── the invoice is protected ───────────────────────────────


def test_a_billed_slot_cannot_be_deleted(Session):
    """`gate_slot_joins` rows are what a partner is invoiced on — deletion would destroy them."""

    async def _seed():
        async with Session() as s:
            slot = GateSlot(chat_id=CHAT, title="P", invite_url="u")
            s.add(slot)
            await s.commit()
            s.add(GateSlotJoin(chat_id=CHAT, telegram_id=777))
            await s.commit()
            return slot.id

    slot_id = asyncio.run(_seed())
    cb = _FakeCallback(f"{slots_section._CB_DROP_OK}{slot_id}")
    _uz(slots_section.drop_confirmed, cb)

    assert len(_rows(Session)) == 1, "an invoiced slot was deleted"
    assert cb.answers and cb.answers[0][1] is True, "the operator got no explanation"


def test_delete_button_is_absent_once_a_slot_has_billed(Session):
    async def _seed():
        async with Session() as s:
            s.add(GateSlot(chat_id=CHAT, title="P", invite_url="u"))
            await s.commit()
            s.add(GateSlotJoin(chat_id=CHAT, telegram_id=777))
            await s.commit()

    asyncio.run(_seed())
    kb = _uz(slots_section.keyboard, None)
    labels = [b.text for row in kb.inline_keyboard for b in row]
    assert not any("🗑" in x for x in labels), "a billed slot still offers deletion"


def test_unbilled_slot_can_be_deleted(Session):
    async def _seed():
        async with Session() as s:
            slot = GateSlot(chat_id=CHAT, title="P", invite_url="u")
            s.add(slot)
            await s.commit()
            return slot.id

    slot_id = asyncio.run(_seed())
    monkey = _FakeCallback(f"{slots_section._CB_DROP_OK}{slot_id}")

    async def _noop(callback, section):
        return True

    import app.presentation.bot.admin.panel as p

    original = p.render_section_edit
    p.render_section_edit = _noop
    try:
        _uz(slots_section.drop_confirmed, monkey)
    finally:
        p.render_section_edit = original

    assert _rows(Session) == []


# ─────────────────────────────── the admin gate ───────────────────────────────


@pytest.mark.parametrize(
    ("handler", "payload"),
    [
        ("add_start", None),
        ("toggle", "1"),
        ("drop_ask", "1"),
        ("drop_confirmed", "1"),
    ],
)
def test_every_mutating_callback_rechecks_the_admin_gate(Session, handler, payload):
    """A stale keyboard in a demoted admin's chat must do nothing at all."""
    prefix = {
        "add_start": slots_section._CB_ADD,
        "toggle": slots_section._CB_TOGGLE,
        "drop_ask": slots_section._CB_DROP,
        "drop_confirmed": slots_section._CB_DROP_OK,
    }[handler]
    cb = _FakeCallback(f"{prefix}{payload or ''}", user_id=OUTSIDER)
    fn = getattr(slots_section, handler)

    if handler == "add_start":
        _uz(fn, cb, _FakeState())
    else:
        _uz(fn, cb)

    assert cb.answers and cb.answers[0][1] is True, f"{handler} did not deny a non-admin"


def test_add_flow_ignores_a_non_admin_message(Session):
    msg = _FakeMessage(text="@partner", user_id=OUTSIDER)
    state = _FakeState()
    _uz(slots_section.add_receive, msg, state)
    assert _rows(Session) == []
    assert state.cleared is True


# ─────────────────────────────── the panel says what the rule is ───────────────────────────────


def test_render_states_the_exposure_cap(Session):
    """An operator asked by a partner for "more visibility" should meet the rule in the panel, not in code."""

    async def _seed():
        async with Session() as s:
            for i in range(5):
                s.add(GateSlot(chat_id=-100 - i, title=f"P{i}", invite_url="u"))
            await s.commit()

    asyncio.run(_seed())
    body = _uz(slots_section.render, None)
    assert "3" in body, "the three-slot cap is not stated anywhere in the panel"


def test_render_survives_an_empty_inventory(Session):
    body = _uz(slots_section.render, None)
    assert body.strip(), "the empty state renders nothing at all"
