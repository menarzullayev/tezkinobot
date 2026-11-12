"""Bounded retry + circuit-breaker for the fragile Telegram (MTProto) calls (Quick-win #3b).

The membership check (``entitlement.py`` → ``get_chat_member``) and the storage-channel forward/fetch
(``telegram.py``) used to hard-fail on ANY Telegram hiccup — a transient network blip or a temporary
server-side RPC error looked identical to a definitive answer. This module adds a *small* bounded
retry-with-backoff that smooths only transient errors, plus a per-call-class circuit breaker that
short-circuits after a run of failures instead of hammering a struggling Telegram.

SECURITY POSTURE (unchanged): this NEVER turns a deny into an allow. ``resilient_call`` only ever
returns the wrapped call's own result or RAISES. Entitlement stays FAIL-CLOSED — an exhausted retry, an
open circuit, or a FloodWait all propagate as an exception that the gate catches and denies. A definitive
answer (``UserNotParticipant`` = a real "not a member") is never retried and never trips the breaker, so
the gate still denies it exactly as before and legitimate non-members can't wedge the circuit open.

FloodWait is treated as non-retryable *here*: we don't sleep a (possibly long) flood cooldown inline on a
request path. Instead the ``on_flood`` hook records a pool-client cooldown (see ``telegram.mark_flood_wait``)
so subsequent calls skip that client, and the error propagates (fail-closed for entitlement).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar

from prometheus_client import Counter

logger = logging.getLogger("tezkino.tg_resilience")

_T = TypeVar("_T")

# Prometheus counters on the default registry (same registry observability.py scrapes at /metrics).
_RETRIES = Counter("tezkino_tg_call_retries_total", "Telegram call retry attempts", ["call_class"])
_CIRCUIT_OPENS = Counter("tezkino_tg_circuit_open_total", "Telegram call circuit-breaker openings", ["call_class"])

# Retry policy (kept deliberately small — this is smoothing, not a resilience framework).
_DEFAULT_ATTEMPTS = 3  # 1 initial + 2 retries
_DEFAULT_BASE_DELAY = 0.2  # exponential: 0.2s, 0.4s

# Circuit-breaker defaults.
_DEFAULT_FAILURE_THRESHOLD = 5  # consecutive infra failures before opening
_DEFAULT_RESET_AFTER = 30.0  # seconds the circuit stays open (short-circuiting to fail-closed)


# --------------------------------------------------------------------------- error classification


def flood_wait_seconds(exc: BaseException) -> float | None:
    """Return the FloodWait cooldown in seconds if ``exc`` is a pyrogram ``FloodWait``, else ``None``.

    Imported lazily so this module stays importable without pyrogram (mirrors ``entitlement.py``)."""
    try:
        from pyrogram.errors import FloodWait  # type: ignore
    except Exception:  # pragma: no cover - pyrogram missing  # noqa: BLE001
        return None
    if isinstance(exc, FloodWait):
        # pyrogram stores the wait seconds on ``.value`` (older builds used ``.x``).
        return float(getattr(exc, "value", getattr(exc, "x", 1)) or 1)
    return None


def is_definitive(exc: BaseException) -> bool:
    """True for errors that are a legitimate *answer*, not a transient failure — never retry these.

    ``UserNotParticipant`` is the load-bearing case: it is Telegram's real "this user is not in the channel"
    reply. Retrying it is pointless and, critically, it must never trip the circuit breaker (else honest
    non-members would wedge it open and deny everyone)."""
    try:
        from pyrogram.errors import UserNotParticipant  # type: ignore
    except Exception:  # pragma: no cover - pyrogram missing  # noqa: BLE001
        return False
    return isinstance(exc, UserNotParticipant)


def is_retryable(exc: BaseException) -> bool:
    """True only for transient errors worth a bounded retry: network/timeout blips and server-side (5xx) RPCs.

    Deliberately conservative — definitive answers, FloodWait, and client-side (4xx) errors are NOT retryable
    (they're handled/re-raised by :func:`resilient_call` before this is consulted)."""
    if isinstance(exc, (asyncio.TimeoutError, ConnectionError, OSError)):
        return True
    # pyrogram RPCError subclasses carry a numeric ``CODE`` class attribute; 5xx = server-side transient.
    code = getattr(exc, "CODE", None)
    return code in (500, 502, 503, 504)


# --------------------------------------------------------------------------- circuit breaker


class CircuitOpenError(RuntimeError):
    """Raised when a call is short-circuited because its circuit breaker is open (fail-closed)."""

    def __init__(self, call_class: str, remaining: float) -> None:
        super().__init__(f"circuit open for {call_class} ({remaining:.1f}s remaining)")
        self.call_class = call_class
        self.remaining = remaining


class CircuitBreaker:
    """Per-call-class breaker: after ``failure_threshold`` consecutive infra failures it opens for
    ``reset_after`` seconds, during which calls short-circuit to a fail-closed raise instead of retrying.

    Only INFRA failures count (transient-exhausted / FloodWait / non-definitive errors). A definitive answer
    resets nothing and trips nothing — :func:`resilient_call` re-raises it before the breaker is touched."""

    def __init__(
        self,
        call_class: str,
        *,
        failure_threshold: int = _DEFAULT_FAILURE_THRESHOLD,
        reset_after: float = _DEFAULT_RESET_AFTER,
    ) -> None:
        self.call_class = call_class
        self.failure_threshold = failure_threshold
        self.reset_after = reset_after
        self._consecutive = 0
        self._opened_until = 0.0

    def _remaining(self) -> float:
        return self._opened_until - time.monotonic()

    def is_open(self) -> bool:
        return self._remaining() > 0.0

    def check(self) -> None:
        """Raise :class:`CircuitOpenError` if the breaker is currently open (no Telegram call is made)."""
        if self.is_open():
            raise CircuitOpenError(self.call_class, self._remaining())

    def record_success(self) -> None:
        self._consecutive = 0
        self._opened_until = 0.0

    def record_failure(self) -> None:
        self._consecutive += 1
        if self._consecutive >= self.failure_threshold and not self.is_open():
            self._opened_until = time.monotonic() + self.reset_after
            _CIRCUIT_OPENS.labels(self.call_class).inc()
            logger.warning(
                "circuit OPEN for %s (%d consecutive failures) — fail-closed for %.0fs",
                self.call_class,
                self._consecutive,
                self.reset_after,
            )


# Shared breakers (one per fragile call class). Module-level singletons so state persists across calls.
membership_breaker = CircuitBreaker("get_chat_member")
forward_breaker = CircuitBreaker("forward")
messages_breaker = CircuitBreaker("get_messages")


# --------------------------------------------------------------------------- the wrapper


async def resilient_call(  # noqa: UP047
    fn: Callable[[], Awaitable[_T]],
    *,
    call_class: str,
    breaker: CircuitBreaker,
    attempts: int = _DEFAULT_ATTEMPTS,
    base_delay: float = _DEFAULT_BASE_DELAY,
    on_flood: Callable[[float], None] | None = None,
) -> _T:
    """Call ``fn`` with a bounded retry-with-backoff and a circuit breaker. Returns ``fn``'s result or RAISES.

    - Circuit open  -> :class:`CircuitOpenError` immediately (no call). Fail-closed.
    - Success       -> reset the breaker, return the result.
    - Definitive    -> re-raise as-is (e.g. ``UserNotParticipant``); no retry, breaker untouched.
    - FloodWait     -> record the cooldown via ``on_flood``, count a breaker failure, re-raise (no inline sleep).
    - Retryable     -> exponential backoff, retry up to ``attempts``; on exhaustion count a failure and raise.
    - Other         -> count a failure and raise (not retried).

    Never returns a fabricated value — an exhausted/short-circuited call always raises, so a caller that
    fail-closes on exception (entitlement) keeps denying. Retry only removes transient false-negatives."""
    breaker.check()  # short-circuit if open -> fail-closed, no Telegram call
    attempt = 0
    while True:
        attempt += 1
        try:
            result = await fn()
        except Exception as exc:
            secs = flood_wait_seconds(exc)
            if secs is not None:
                if on_flood is not None:
                    on_flood(secs)
                breaker.record_failure()
                raise
            if is_definitive(exc):
                raise  # a real answer (e.g. not-a-participant) — not an infra failure
            if attempt < attempts and is_retryable(exc):
                _RETRIES.labels(call_class).inc()
                delay = base_delay * (2 ** (attempt - 1))
                logger.info(
                    "retrying %s after %s (attempt %d/%d, backoff %.2fs)",
                    call_class,
                    type(exc).__name__,
                    attempt,
                    attempts,
                    delay,
                )
                await asyncio.sleep(delay)
                continue
            breaker.record_failure()
            raise
        else:
            breaker.record_success()
            return result
