"""Quick-win #3b: bounded retry + circuit breaker for fragile Telegram calls.

Security invariant under test: `resilient_call` only ever RETURNS the wrapped call's own result or RAISES —
it never fabricates a success. A definitive answer (``UserNotParticipant``) is re-raised untouched and never
trips the breaker; a FloodWait is recorded (cooldown hook) and re-raised without an inline sleep; only
transient errors are retried; exhaustion / open-circuit propagate as an exception (fail-closed for callers).

``base_delay=0.0`` keeps the retry backoff instantaneous so these run fast.
"""

import asyncio

import pytest
from pyrogram.errors import FloodWait, UserNotParticipant

from app.infrastructure.tg_resilience import CircuitBreaker, CircuitOpenError, resilient_call


def _run(coro):
    return asyncio.run(coro)


# --------------------------------------------------------------------------- retry behavior


def test_transient_error_retried_then_succeeds():
    calls = {"n": 0}

    async def fn():
        calls["n"] += 1
        if calls["n"] < 3:
            raise TimeoutError()  # transient — retryable
        return "ok"

    breaker = CircuitBreaker("t")
    result = _run(resilient_call(fn, call_class="t", breaker=breaker, base_delay=0.0))
    assert result == "ok"
    assert calls["n"] == 3  # 1 initial + 2 retries
    assert breaker.is_open() is False  # eventual success does not trip the breaker


def test_all_retries_exhausted_raises():
    calls = {"n": 0}

    async def fn():
        calls["n"] += 1
        raise ConnectionError("network down")  # transient but permanent here

    breaker = CircuitBreaker("t")
    with pytest.raises(ConnectionError):
        _run(resilient_call(fn, call_class="t", breaker=breaker, attempts=3, base_delay=0.0))
    assert calls["n"] == 3  # exhausted the attempt budget, then raised (fail-closed for the caller)


def test_definitive_error_not_retried_and_propagates():
    calls = {"n": 0}

    async def fn():
        calls["n"] += 1
        raise UserNotParticipant()  # a REAL answer, not a transient failure

    breaker = CircuitBreaker("t")
    with pytest.raises(UserNotParticipant):
        _run(resilient_call(fn, call_class="t", breaker=breaker, base_delay=0.0))
    assert calls["n"] == 1  # never retried
    assert breaker.is_open() is False  # and never counts toward opening the breaker


def test_non_retryable_error_not_retried():
    calls = {"n": 0}

    async def fn():
        calls["n"] += 1
        raise ValueError("bad arg")  # neither transient nor definitive → surface immediately

    breaker = CircuitBreaker("t")
    with pytest.raises(ValueError):
        _run(resilient_call(fn, call_class="t", breaker=breaker, base_delay=0.0))
    assert calls["n"] == 1


# --------------------------------------------------------------------------- FloodWait handling


def test_flood_wait_records_cooldown_and_propagates_without_retry():
    recorded = {}
    calls = {"n": 0}

    async def fn():
        calls["n"] += 1
        raise FloodWait(value=9)

    def on_flood(secs):
        recorded["secs"] = secs

    breaker = CircuitBreaker("t")
    with pytest.raises(FloodWait):
        _run(resilient_call(fn, call_class="t", breaker=breaker, base_delay=0.0, on_flood=on_flood))
    assert recorded["secs"] == 9.0  # cooldown hook fired with the flood seconds
    assert calls["n"] == 1  # not retried inline (we never sleep a flood on a request path)


# --------------------------------------------------------------------------- circuit breaker


def test_circuit_opens_after_threshold_then_short_circuits():
    calls = {"n": 0}

    async def fn():
        calls["n"] += 1
        raise ConnectionError("down")

    breaker = CircuitBreaker("t", failure_threshold=3, reset_after=30.0)
    # Each call is one infra failure (no retries here → attempts=1). Threshold reached on the 3rd.
    for _ in range(3):
        with pytest.raises(ConnectionError):
            _run(resilient_call(fn, call_class="t", breaker=breaker, attempts=1, base_delay=0.0))
    assert breaker.is_open() is True
    calls_before = calls["n"]

    # Now open → the next call short-circuits to CircuitOpenError WITHOUT invoking fn (fail-closed).
    with pytest.raises(CircuitOpenError):
        _run(resilient_call(fn, call_class="t", breaker=breaker, attempts=1, base_delay=0.0))
    assert calls["n"] == calls_before  # fn was never called while the circuit was open


def test_circuit_recovers_after_reset_window_and_success_closes_it():
    async def boom():
        raise ConnectionError("down")

    async def ok():
        return "ok"

    breaker = CircuitBreaker("t", failure_threshold=2, reset_after=30.0)
    for _ in range(2):
        with pytest.raises(ConnectionError):
            _run(resilient_call(boom, call_class="t", breaker=breaker, attempts=1, base_delay=0.0))
    assert breaker.is_open() is True

    # Simulate the reset window elapsing.
    breaker._opened_until = 0.0
    assert breaker.is_open() is False

    # A success now goes through and resets the consecutive-failure counter.
    assert _run(resilient_call(ok, call_class="t", breaker=breaker, attempts=1, base_delay=0.0)) == "ok"
    assert breaker._consecutive == 0


def test_definitive_answers_never_open_the_circuit():
    async def fn():
        raise UserNotParticipant()

    breaker = CircuitBreaker("t", failure_threshold=2)
    for _ in range(5):  # a legitimate non-member answered repeatedly must NOT wedge the breaker open
        with pytest.raises(UserNotParticipant):
            _run(resilient_call(fn, call_class="t", breaker=breaker, attempts=3, base_delay=0.0))
    assert breaker.is_open() is False


def test_pool_is_not_constructed_at_import_time():
    """The MTProto pool must be built inside the running loop, never at module import.

    pyrotgfork >= 2.2 binds asyncio primitives when a Client is constructed, so an import-time pool attaches
    to the wrong loop and `await client.start()` raises "got Future attached to a different loop" — MTProto
    stays degraded (no playback, no storage forward) while the app boots green. Importing app.infrastructure.telegram here
    must therefore leave the pool EMPTY, with build_clients() available for start_all_clients() to call.
    """
    import app.infrastructure.telegram as tg

    assert tg.clients == [], "pool was constructed at import time — start() will bind to the wrong event loop"
    assert callable(tg.build_clients)
    # tg_client stays importable and fail-closed while the pool is empty (callers rely on this).
    assert getattr(tg.tg_client, "is_connected", False) is False
