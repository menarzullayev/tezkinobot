"""Healthchecks heartbeat: /start at boot, a ping while ready, /fail while not, nothing without a key.

The HTTP side is a fake transport (no network). The ping key is a fake value; the tests check that it never reaches a
log record. Clock and probes are injected or patched.
"""

import asyncio
import io
import logging
import time
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.infrastructure import heartbeat
from app.infrastructure.logging_setup import configure_logging

KEY = "test-ping-key"


def _client(sent: list[str], fail: bool = False) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if fail:
            raise httpx.ConnectError("refused", request=request)
        sent.append(str(request.url))
        return httpx.Response(200, text="OK")

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _probe(answer: bool) -> Callable[[], Any]:
    async def probe() -> bool:
        return answer

    return probe


def test_no_key_sends_nothing_but_checks_still_run() -> None:
    sent: list[str] = []

    async def _go() -> bool:
        beat = heartbeat.Beat("", "tezkinobot-app", _client(sent))
        return await beat.once(_probe(True), _probe(True))

    assert asyncio.run(_go()) is True
    assert sent == []


def test_start_then_plain_ping_while_ready() -> None:
    sent: list[str] = []

    async def _go() -> None:
        beat = heartbeat.Beat(KEY, "tezkinobot-app", _client(sent))
        assert await beat.once(_probe(True), _probe(True)) is True  # boot: /start only
        assert await beat.once(_probe(True), _probe(True)) is True

    asyncio.run(_go())
    assert sent == [
        f"https://hc-ping.com/{KEY}/tezkinobot-app/start?create=1",
        f"https://hc-ping.com/{KEY}/tezkinobot-app",
    ]


def test_not_ready_sends_fail() -> None:
    sent: list[str] = []

    async def _go() -> list[bool]:
        beat = heartbeat.Beat(KEY, "tezkinobot-app", _client(sent))
        await beat.once(_probe(False), _probe(True))  # the boot cycle sends /start only
        return [await beat.once(_probe(False), _probe(True))]

    assert asyncio.run(_go()) == [False]
    assert sent == [
        f"https://hc-ping.com/{KEY}/tezkinobot-app/start?create=1",
        f"https://hc-ping.com/{KEY}/tezkinobot-app/fail",
    ]


def test_database_down_is_not_ready() -> None:
    sent: list[str] = []

    async def _go() -> bool:
        beat = heartbeat.Beat(KEY, "tezkinobot-app", _client(sent))
        await beat.once(_probe(True), _probe(False))  # boot
        return await beat.once(_probe(True), _probe(False))

    assert asyncio.run(_go()) is False
    assert sent[-1].endswith("/fail")


def test_telegram_older_than_five_minutes_is_not_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = {"now": 1000.0}
    monkeypatch.setattr(time, "monotonic", lambda: clock["now"])
    sent: list[str] = []

    async def _go() -> list[bool]:
        beat = heartbeat.Beat(KEY, "tezkinobot-app", _client(sent))
        await beat.once(_probe(True), _probe(True))  # boot
        first = await beat.once(_probe(True), _probe(True))
        clock["now"] += heartbeat.TELEGRAM_FRESH_S + 1
        second = await beat.once(_probe(False), _probe(True))
        return [first, second]

    assert asyncio.run(_go()) == [True, False]
    assert sent[-1].endswith("/fail")


def test_failed_ping_is_logged_without_the_key(caplog: pytest.LogCaptureFixture) -> None:
    async def _go() -> None:
        beat = heartbeat.Beat(KEY, "tezkinobot-app", _client([], fail=True))
        await beat.once(_probe(True), _probe(True))

    with caplog.at_level(logging.DEBUG):
        asyncio.run(_go())
    messages = [record.getMessage() for record in caplog.records]
    assert any("heartbeat ping failed" in message for message in messages)
    assert not any(KEY in message for message in messages)


def test_telegram_probe_is_false_without_a_bot() -> None:
    assert asyncio.run(heartbeat.telegram_answers(None)) is False


def test_database_probe_is_false_on_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken() -> Any:
        raise RuntimeError("no database")

    monkeypatch.setattr(heartbeat, "async_session", broken)
    assert asyncio.run(heartbeat.database_answers()) is False


def test_debug_logging_never_shows_the_ping_key(caplog: pytest.LogCaptureFixture) -> None:
    """httpx logs each request URL at INFO by default; the logging setup keeps httpx and httpcore at WARNING."""
    buffer = io.StringIO()
    configure_logging("DEBUG", stream=buffer)
    logging.getLogger().addHandler(caplog.handler)
    caplog.set_level(logging.DEBUG)
    sent: list[str] = []

    async def _go() -> None:
        beat = heartbeat.Beat(KEY, "tezkinobot-app", _client(sent))
        await beat.once(_probe(True), _probe(True))
        await beat.once(_probe(True), _probe(True))

    asyncio.run(_go())
    assert len(sent) == 2
    assert logging.getLogger("httpx").getEffectiveLevel() == logging.WARNING
    assert KEY not in caplog.text
    assert KEY not in buffer.getvalue()
