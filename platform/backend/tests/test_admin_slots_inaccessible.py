"""Admin slot prompts answer an expired (inaccessible) panel message too.

aiogram's InaccessibleMessage is not a Message, but it does have `.answer`. A panel older than 48 hours arrives as
an InaccessibleMessage. The "add slot" and "drop slot" buttons must still ask their question there; the guard is
`is not None`, not an isinstance check on Message. Without the question the FSM state would stay open silently.
"""

import asyncio
from typing import Any, cast

import pytest
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery, Chat, InaccessibleMessage

from app.presentation.bot.admin.sections import slots


class _FakeState:
    async def set_state(self, *_args: Any, **_kwargs: Any) -> None:
        return None


class _FakeCallback:
    def __init__(self, message: InaccessibleMessage | None) -> None:
        self.from_user = type("User", (), {"id": 1})()
        self.message = message
        self.data = ""
        self.answers: list[str] = []

    async def answer(self, text: str | None = None, **_kwargs: Any) -> None:
        self.answers.append(text or "")


def _inaccessible() -> InaccessibleMessage:
    chat = Chat(id=1, type=ChatType.PRIVATE)
    return InaccessibleMessage(chat=chat, message_id=7, date=0)


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record every question sent through InaccessibleMessage.answer."""
    sent: list[str] = []

    async def _record(self: InaccessibleMessage, text: str, **_kwargs: Any) -> None:
        sent.append(text)

    monkeypatch.setattr(InaccessibleMessage, "answer", _record)
    monkeypatch.setattr("app.presentation.bot.admin.panel.is_bot_admin", lambda _uid: True)
    return sent


def test_add_start_asks_on_inaccessible_panel(asked: list[str]) -> None:
    cb = _FakeCallback(_inaccessible())
    asyncio.run(slots.add_start(cast(CallbackQuery, cb), cast(Any, _FakeState())))
    assert len(asked) == 1
    assert cb.answers  # the spinner is cleared as well


def test_drop_ask_asks_on_inaccessible_panel(asked: list[str]) -> None:
    cb = _FakeCallback(_inaccessible())
    cb.data = f"{slots._CB_DROP}42"
    asyncio.run(slots.drop_ask(cast(CallbackQuery, cb)))
    assert len(asked) == 1
    assert cb.answers
