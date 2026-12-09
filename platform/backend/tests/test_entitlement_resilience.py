"""Quick-win #3b integration: the CHANNEL_GATED membership check stays FAIL-CLOSED under the new retry layer.

The security contract: retry only smooths a TRANSIENT false-negative into a correct read — it never turns a
deny into an allow. Every failure mode below (definitive not-a-member, exhausted transient, FloodWait, open
circuit) must still DENY with JOIN_CHANNEL. Only a genuine successful membership read allows.

Runs through the real `ChannelMembershipGate` with its default checker (`default_membership_check`), so the
retry wrapper + circuit breaker + pool-cooldown hook are all exercised end to end. `tg_client` is faked; the
retry backoff sleep is stubbed so the tests stay fast.
"""

from typing import Any
import pytest
import asyncio

from pyrogram.enums import ChatMemberStatus
from pyrogram.errors import FloodWait, UserNotParticipant

from app.infrastructure import telegram
from app.modules.access_entitlement.domain.entitlement import (
    AccessPolicy,
    EntitlementContext,
    RequiredAction,
    ViewerIdentity,
)
from app.modules.access_entitlement.infrastructure.telegram_membership import default_membership_check
from app.modules.access_entitlement.application.entitlement import ChannelMembershipGate
from app.infrastructure.tg_resilience import membership_breaker

CHANNEL_ID = -100123
VIEWER = ViewerIdentity(telegram_id=777)


def _ctx() -> EntitlementContext:
    return EntitlementContext(content_id="film-1", access_policy=AccessPolicy.CHANNEL_GATED, viewer=VIEWER)


class _Member:
    def __init__(self, status):
        self.status = status


class _FakeTgClient:
    """Minimal `tg_client`: is_connected + a settable `flood_until` (for the cooldown hook) + a scripted
    `get_chat_member` that counts calls."""

    def __init__(self, handler):
        self.is_connected = True
        self.flood_until = 0.0
        self.calls = 0
        self._handler = handler

    async def get_chat_member(self, channel_id, telegram_id):
        self.calls += 1
        return await self._handler(self.calls, channel_id, telegram_id)


def _install(monkeypatch: pytest.MonkeyPatch, handler: Any) -> _FakeTgClient:
    """Reset the shared breaker, stub the retry sleep, and patch in a fake tg_client. Returns the fake."""
    membership_breaker.record_success()  # isolate from other tests' breaker state
    fake = _FakeTgClient(handler)
    monkeypatch.setattr(telegram, "tg_client", fake)

    async def _no_sleep(*_a, **_k):
        return None

    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    return fake


# --------------------------------------------------------------------------- transient smoothed -> ALLOW


def test_transient_error_retried_then_allows(monkeypatch):
    async def handler(n, channel_id, telegram_id):
        if n == 1:
            raise TimeoutError()  # one transient blip
        return _Member(ChatMemberStatus.MEMBER)

    fake = _install(monkeypatch, handler)
    gate = ChannelMembershipGate(channel_id=CHANNEL_ID, is_member=default_membership_check)
    decision = asyncio.run(gate.evaluate(_ctx()))
    assert decision.allow is True  # the retry recovered a real membership read
    assert fake.calls == 2


# --------------------------------------------------------------------------- definitive -> DENY (not retried)


def test_user_not_participant_denies_and_is_not_retried(monkeypatch):
    async def handler(n, channel_id, telegram_id):
        raise UserNotParticipant()  # the real "not a member" answer

    fake = _install(monkeypatch, handler)
    gate = ChannelMembershipGate(channel_id=CHANNEL_ID, is_member=default_membership_check)
    decision = asyncio.run(gate.evaluate(_ctx()))
    assert decision.allow is False
    assert decision.required_action is RequiredAction.JOIN_CHANNEL
    assert fake.calls == 1  # definitive answer → no wasted retries, and it stays a deny


# --------------------------------------------------------------------------- exhausted transient -> DENY


def test_persistent_transient_exhausts_and_fails_closed(monkeypatch):
    async def handler(n, channel_id, telegram_id):
        raise ConnectionError("telegram unreachable")  # never recovers within the attempt budget

    fake = _install(monkeypatch, handler)
    gate = ChannelMembershipGate(channel_id=CHANNEL_ID, is_member=default_membership_check)
    decision = asyncio.run(gate.evaluate(_ctx()))
    assert decision.allow is False  # CRITICAL: exhausted retries deny, never allow
    assert decision.required_action is RequiredAction.JOIN_CHANNEL
    assert fake.calls == 3  # 1 initial + 2 retries, then fail-closed


# --------------------------------------------------------------------------- FloodWait -> DENY + pool cooldown


def test_flood_wait_denies_and_cools_the_client(monkeypatch):
    async def handler(n, channel_id, telegram_id):
        raise FloodWait(value=5)

    fake = _install(monkeypatch, handler)
    gate = ChannelMembershipGate(channel_id=CHANNEL_ID, is_member=default_membership_check)
    decision = asyncio.run(gate.evaluate(_ctx()))
    assert decision.allow is False  # rate-limited → can't confirm membership → fail-closed
    assert decision.required_action is RequiredAction.JOIN_CHANNEL
    assert fake.calls == 1  # not retried inline
    assert telegram.client_cooldown_remaining(fake) > 0.0  # the cooldown hook fired


# --------------------------------------------------------------------------- open circuit -> DENY (short-circuit)


def test_open_circuit_short_circuits_to_deny(monkeypatch):
    async def handler(n, channel_id, telegram_id):
        raise ConnectionError("down")

    fake = _install(monkeypatch, handler)
    gate = ChannelMembershipGate(channel_id=CHANNEL_ID, is_member=default_membership_check)

    # Drive the breaker to its open threshold; every evaluate denies (fail-closed) along the way.
    for _ in range(membership_breaker.failure_threshold):
        assert asyncio.run(gate.evaluate(_ctx())).allow is False
    assert membership_breaker.is_open() is True
    calls_before = fake.calls

    # Circuit now open → the next evaluate denies WITHOUT touching Telegram.
    decision = asyncio.run(gate.evaluate(_ctx()))
    assert decision.allow is False
    assert decision.required_action is RequiredAction.JOIN_CHANNEL
    assert fake.calls == calls_before  # short-circuited: no get_chat_member call

    membership_breaker.record_success()  # leave the shared breaker clean for other tests
