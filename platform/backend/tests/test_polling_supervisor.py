"""The bot must recover from a network outage on its own (incident: 2026-07-20 power cut).

What happened: the box lost power and rebooted. systemd started the unit before systemd-resolved was ready,
`getUpdates` failed with "Temporary failure in name resolution" 5 seconds in, and the polling task died. The
process stayed alive serving HTTP, so the unit read `active (running)` and systemd never restarted it — the
bot was offline for ~18 minutes and only came back when a human restarted it. The MTProto pool rode out the
identical outage because pyrogram retries internally; aiogram had no such loop and nothing supervised it.

The old code logged the death and did nothing else, which is what made the outage silent AND permanent.

These tests pin the recovery contract:
  * a transient failure is retried in-process — a blip must not take the streaming API down with it;
  * an outage that outlives the retry budget escalates to systemd instead of pretending to be healthy;
  * `start_polling` returning cleanly counts as an outage too (it is an infinite loop by contract);
  * a long healthy run before a failure restarts the budget, so weeks of uptime are not spent by one blip;
  * shutdown cancellation is NOT an outage — it must not retry or trigger an exit.
"""

import asyncio
from collections.abc import Coroutine
from typing import Any, cast

import pytest
from aiogram import Bot, Dispatcher

from app import main as main_mod


def _supervise(dp: _FakeDispatcher) -> Coroutine[Any, Any, None]:
    """Hand the scripted fake to the production coroutine; the fake stands in for aiogram's Dispatcher and Bot."""
    return main_mod._supervised_polling(cast(Dispatcher, dp), cast(Bot, object()))


class _FakeDispatcher:
    """Drives `start_polling` through a scripted sequence of outcomes.

    Each entry is either an exception to raise, `"clean"` to return normally, or `"hang"` to block forever
    (a healthy poller).
    """

    def __init__(self, script):
        self.script = list(script)
        self.calls = 0
        self.hanging = asyncio.Event()  # set when polling reaches a healthy "hang" step

    async def start_polling(self, bot, **kwargs):
        self.calls += 1
        step: Any = self.script.pop(0) if self.script else "hang"
        if step == "hang":
            self.hanging.set()
            await asyncio.Event().wait()
        if step == "clean":
            return
        raise step


@pytest.fixture
def no_backoff(monkeypatch):
    """Collapse the backoff so the tests assert control flow, not wall-clock."""
    monkeypatch.setattr(main_mod, "_POLL_BACKOFF_S", (0,))


@pytest.fixture
def exits(monkeypatch):
    """Capture the escalation instead of SIGTERM-ing the test runner."""
    calls = []
    monkeypatch.setattr(main_mod, "_request_process_exit", lambda: calls.append("exit"))
    return calls


async def _until_hanging(dp: _FakeDispatcher) -> None:
    """Wait for the healthy step instead of a fixed sleep: a slow runner must not change the call count."""
    await asyncio.wait_for(dp.hanging.wait(), timeout=5)


def _run(coro, timeout=5):
    async def _main():
        return await asyncio.wait_for(coro, timeout)

    return asyncio.run(_main())


# ─────────────────────────────── retry ───────────────────────────────


def test_transient_failure_is_retried_not_fatal(no_backoff, exits):
    """The incident case: DNS is not up yet, then it is."""
    dp = _FakeDispatcher([OSError("Temporary failure in name resolution"), "hang"])

    async def _go():
        task = asyncio.create_task(_supervise(dp))
        await _until_hanging(dp)  # the failure, the backoff and the re-entry into polling have happened
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    _run(_go())
    assert dp.calls == 2, "polling was not retried after a transient failure"
    assert exits == [], "a single transient failure must not take the process down"


def test_clean_return_counts_as_an_outage(no_backoff, exits):
    """`start_polling` is an infinite loop by contract; returning at all means the bot stopped consuming."""
    dp = _FakeDispatcher(["clean", "hang"])

    async def _go():
        task = asyncio.create_task(_supervise(dp))
        await _until_hanging(dp)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    _run(_go())
    assert dp.calls == 2, "a clean return was treated as success and polling was never restarted"


# ─────────────────────────────── escalation ───────────────────────────────


def test_persistent_failure_escalates_to_systemd(no_backoff, exits):
    """Once the budget is spent the process must exit — an `active` unit with a dead bot is the bug."""
    dp = _FakeDispatcher([RuntimeError("Unauthorized")] * main_mod._POLL_MAX_ATTEMPTS)
    _run(_supervise(dp))

    assert exits == ["exit"], "polling failed its whole budget without handing over to systemd"
    assert dp.calls == main_mod._POLL_MAX_ATTEMPTS


def test_budget_is_not_spent_by_one_blip_after_a_healthy_run(monkeypatch, no_backoff, exits):
    """A poller that ran for a long time then dropped starts a fresh budget.

    Without this, transient blips accumulate over weeks and eventually trip the escalation for no reason.
    """
    monkeypatch.setattr(main_mod, "_POLL_HEALTHY_AFTER_S", 0.0)  # every run counts as healthy
    dp = _FakeDispatcher([OSError("blip")] * (main_mod._POLL_MAX_ATTEMPTS + 3) + ["hang"])

    async def _go():
        task = asyncio.create_task(_supervise(dp))
        await _until_hanging(dp)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    _run(_go())
    assert exits == [], "the attempt counter did not reset after a healthy run — one blip spent the budget"
    assert dp.calls > main_mod._POLL_MAX_ATTEMPTS


# ─────────────────────────────── shutdown ───────────────────────────────


def test_shutdown_cancellation_is_not_an_outage(no_backoff, exits):
    """Cancelling on shutdown must not retry, and must not ask systemd to restart us."""
    dp = _FakeDispatcher(["hang"])

    async def _go():
        task = asyncio.create_task(_supervise(dp))
        await _until_hanging(dp)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    _run(_go())
    assert dp.calls == 1, "cancellation was treated as a failure and polling restarted"
    assert exits == [], "a clean shutdown must not trigger a systemd restart"
