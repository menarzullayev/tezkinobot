"""Behaviour pins for `notifications.send_to` before its retry moves to app/resilience (0008.81).

Current contract: a FloodWait is honoured for its full value (no cap), retried once; a second FloodWait gives
False; any other error gives False without a retry; an offline bot sends nothing.
"""

import asyncio
from typing import Any

import pytest
from pyrogram.errors import FloodWait

import importlib

import app.notifications as notif

# Other test modules replace `notif.send_to` with a fake and do not restore it; keep the real function from import time.
_send_to = notif.send_to


class _FakeBot:
    def __init__(self, script: list[Any]) -> None:
        self.is_connected = True
        self.script = list(script)
        self.sent: list[tuple[int, str]] = []

    async def send_message(self, chat_id: int, text: str) -> None:
        self.sent.append((chat_id, text))
        outcome = self.script.pop(0) if self.script else None
        if outcome is not None:
            raise outcome


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    waits: list[float] = []

    async def _record(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", _record)
    return waits


def _use(monkeypatch: pytest.MonkeyPatch, bot: _FakeBot) -> None:
    # send_to resolves `.telegram` at call time, so patch whatever module object is registered now.
    monkeypatch.setattr(importlib.import_module("app.telegram"), "tg_client", bot)


@pytest.mark.asyncio
async def test_success_sends_once(monkeypatch: pytest.MonkeyPatch, sleeps: list[float]) -> None:
    bot = _FakeBot([])
    _use(monkeypatch, bot)
    assert await _send_to(101, "hi") is True
    assert len(bot.sent) == 1 and sleeps == []


@pytest.mark.asyncio
async def test_one_flood_wait_is_honoured_then_retried(monkeypatch: pytest.MonkeyPatch, sleeps: list[float]) -> None:
    bot = _FakeBot([FloodWait(value=7)])
    _use(monkeypatch, bot)
    assert await _send_to(101, "hi") is True
    assert len(bot.sent) == 2 and sleeps == [7]


@pytest.mark.asyncio
async def test_second_flood_wait_gives_up(monkeypatch: pytest.MonkeyPatch, sleeps: list[float]) -> None:
    bot = _FakeBot([FloodWait(value=7), FloodWait(value=9)])
    _use(monkeypatch, bot)
    assert await _send_to(101, "hi") is False
    assert len(bot.sent) == 2 and sleeps == [7]


@pytest.mark.asyncio
async def test_long_flood_wait_is_not_capped(monkeypatch: pytest.MonkeyPatch, sleeps: list[float]) -> None:
    bot = _FakeBot([FloodWait(value=120)])
    _use(monkeypatch, bot)
    assert await _send_to(101, "hi") is True
    assert sleeps == [120]


@pytest.mark.asyncio
async def test_other_error_is_not_retried(monkeypatch: pytest.MonkeyPatch, sleeps: list[float]) -> None:
    bot = _FakeBot([RuntimeError("boom")])
    _use(monkeypatch, bot)
    assert await _send_to(101, "hi") is False
    assert len(bot.sent) == 1 and sleeps == []


@pytest.mark.asyncio
async def test_offline_bot_sends_nothing(monkeypatch: pytest.MonkeyPatch, sleeps: list[float]) -> None:
    bot = _FakeBot([])
    bot.is_connected = False
    _use(monkeypatch, bot)
    assert await _send_to(101, "hi") is False
    assert bot.sent == [] and sleeps == []
