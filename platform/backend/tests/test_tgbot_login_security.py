"""ADR-022 — the login-code phishing chain must stay broken.

The hole this pins shut: `/auth/generate-code` is unauthenticated (`auth.py:117` says so), and `/start <CODE>`
used to bind the code to whoever tapped, with no confirmation. So an attacker minted a code, sent the victim
`t.me/<bot>?start=CODE`, and one tap handed the attacker a live session as that victim — textbook device-code
phishing.

Two invariants keep it closed, and both are asserted against the DB rather than against copy:
  1. a deep link NEVER claims a login code, no matter how valid the code is;
  2. `/login <CODE>` only PROMPTS — the row is bound solely by an explicit confirmation press, which
     re-validates the row at press time (a prompt can sit open while the code expires or is claimed).
"""

from typing import Any
import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from aiogram.types import Chat, Message

from app.infrastructure.database import Base
from app.infrastructure.models import LoginCode
from app.presentation.bot import funnel as funnel_mod
from app.shared.time_utils import utcnow

VICTIM_ID = 1808327630
ATTACKER_ID = 4242


# ----------------------------------------------------------------------------- harness


async def _new_db():
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class _FakeMessage:
    """Captures what the handler replied, so assertions read as 'what the user saw'."""

    def __init__(self, user_id=VICTIM_ID):
        self.from_user = SimpleNamespace(id=user_id, username="u", first_name="U", last_name=None)
        self.replies: list[str] = []
        self.markups: list[object] = []

    async def answer(self, text, **kwargs):
        self.replies.append(text)
        self.markups.append(kwargs.get("reply_markup"))
        return SimpleNamespace()


class _FakeCallback:
    def __init__(self, data, user_id=VICTIM_ID):
        self.data = data
        self.from_user = SimpleNamespace(id=user_id, username="u", first_name="U", last_name=None)
        self.answers: list[tuple[Any, ...]] = []
        # A real aiogram Message: the handler only edits when `callback.message` is a Message (InaccessibleMessage
        # has no edit_text). The recording edit_text is set on the instance.
        msg = Message.model_construct(
            message_id=1,
            date=datetime(2024, 1, 1, tzinfo=UTC),
            chat=Chat.model_construct(id=VICTIM_ID, type="private"),
        )
        object.__setattr__(msg, "edit_text", self._edit)
        self.message = msg
        self.edits: list[str] = []

    async def answer(self, text=None, **kwargs):
        self.answers.append((text, kwargs.get("show_alert", False)))

    async def _edit(self, text, **kwargs):
        self.edits.append(text)


async def _seed_code(Session, code="ABCD1234", *, claimed_by=None, minutes=5):
    async with Session() as db:
        db.add(
            LoginCode(
                code=code,
                telegram_id=claimed_by,
                expires_at=utcnow() + __import__("datetime").timedelta(minutes=minutes),
                request_ip="203.0.113.7",
                device_label="Chrome · Windows",
            )
        )
        await db.commit()


async def _claimed_by(Session, code="ABCD1234"):
    async with Session() as db:
        row = (await db.execute(select(LoginCode).where(LoginCode.code == code))).scalar_one()
        return row.telegram_id


def _patch(monkeypatch, Session):
    monkeypatch.setattr(funnel_mod, "async_session", Session)

    # get_or_create_user touches the real sessionmaker; the handlers under test do not need it.
    async def _noop(*a, **k):
        return SimpleNamespace(telegram_id=VICTIM_ID)

    monkeypatch.setattr(funnel_mod, "get_or_create_user", _noop)


# ----------------------------------------------------------------------------- 1. the blocker


def test_deep_link_never_claims_a_login_code(monkeypatch):
    """THE regression guard. A perfectly valid, unexpired, unclaimed code tapped via a deep link must NOT
    bind — that single tap was the whole attack."""

    async def _run():
        engine, Session = await _new_db()
        _patch(monkeypatch, Session)
        await _seed_code(Session)

        msg = _FakeMessage(user_id=VICTIM_ID)
        await funnel_mod.start_deep_link(msg, SimpleNamespace(args="ABCD1234"))

        claimed = await _claimed_by(Session)
        await engine.dispose()
        return claimed, msg.replies

    claimed, replies = asyncio.run(_run())
    assert claimed is None, "deep link claimed a login code — the phishing chain is OPEN again"
    # …and the user is told what to do instead of getting a confusing "promo code not found".
    assert replies and "/login" in replies[0]


# ----------------------------------------------------------------------------- 2. /login only prompts


def test_login_command_prompts_and_does_not_bind(monkeypatch):
    async def _run():
        engine, Session = await _new_db()
        _patch(monkeypatch, Session)
        await _seed_code(Session)

        msg = _FakeMessage()
        await funnel_mod.login_command(msg, SimpleNamespace(args="ABCD1234"))

        claimed = await _claimed_by(Session)
        await engine.dispose()
        return claimed, msg.replies, msg.markups

    claimed, replies, markups = asyncio.run(_run())
    assert claimed is None, "/login bound the code without confirmation"
    assert markups[0] is not None, "no confirmation keyboard was offered"
    # The prompt must show WHAT is being approved — a context-free prompt is the one people click through.
    assert "Chrome" in replies[0] and "203.0.113.7" in replies[0]


# ----------------------------------------------------------------------------- 3. confirm / cancel


def test_confirmation_binds_to_the_presser(monkeypatch):
    async def _run():
        engine, Session = await _new_db()
        _patch(monkeypatch, Session)
        await _seed_code(Session)

        cb = _FakeCallback(f"{funnel_mod._CB_LOGIN_OK}ABCD1234", user_id=VICTIM_ID)
        await funnel_mod.login_confirm(cb)

        claimed = await _claimed_by(Session)
        await engine.dispose()
        return claimed, cb.edits

    claimed, edits = asyncio.run(_run())
    assert claimed == VICTIM_ID  # bound to who PRESSED, never to anything in the payload
    assert edits


def test_cancel_leaves_the_code_unclaimed(monkeypatch):
    async def _run():
        engine, Session = await _new_db()
        _patch(monkeypatch, Session)
        await _seed_code(Session)

        cb = _FakeCallback(funnel_mod._CB_LOGIN_NO)
        await funnel_mod.login_cancel(cb)

        claimed = await _claimed_by(Session)
        await engine.dispose()
        return claimed

    assert asyncio.run(_run()) is None


def test_confirmation_revalidates_at_press_time(monkeypatch):
    """A prompt can sit open. Expiry, a race, or a bogus code must all be caught when the button is pressed,
    not only when it was rendered."""

    async def _run():
        engine, Session = await _new_db()
        _patch(monkeypatch, Session)
        await _seed_code(Session, "EXPIRED1", minutes=-1)
        await _seed_code(Session, "TAKEN123", claimed_by=ATTACKER_ID)

        out = {}
        for code in ("EXPIRED1", "TAKEN123", "NOSUCH99"):
            cb = _FakeCallback(f"{funnel_mod._CB_LOGIN_OK}{code}")
            await funnel_mod.login_confirm(cb)
            out[code] = (cb.answers, cb.edits)

        still_theirs = await _claimed_by(Session, "TAKEN123")
        await engine.dispose()
        return out, still_theirs

    out, still_theirs = asyncio.run(_run())
    for code, (answers, edits) in out.items():
        assert answers and answers[0][1] is True, f"{code}: expected an alert"
        assert not edits, f"{code}: must not report success"
    assert still_theirs == ATTACKER_ID, "an already-claimed code was re-bound"
