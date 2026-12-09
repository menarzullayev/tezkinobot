"""Observability: request-id + access-log middleware, and readiness checks (production-readiness).

- `request_context_middleware`: assigns/propagates an `X-Request-ID`, times each request, logs one access
  line (method, path, status, duration, request-id). Infra-probe paths are kept quiet.
- `check_readiness`: pings the platform DB AND the core store, returning per-dependency status so `/readyz`
  can fail closed (503) when a dependency is down. Liveness (`/livez`) stays dependency-free. It ALSO attaches
  an informational `telegram` section (token/pool/storage) that is FAIL-SOFT: a down/absent Telegram side is
  reported as degraded but never flips `/readyz` to 503 (boot-without-Telegram is a supported mode — tickets,
  admin and seed still work without bot credentials).
"""

import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy import text
from starlette.requests import Request
from starlette.responses import Response

from .core_store import core_async_session
from .database import async_session

logger = logging.getLogger("tezkino.access")

# Infra-polled paths — don't spam the access log with probe traffic.
_QUIET_PATHS = {"/livez", "/readyz", "/health", "/metrics"}

# Prometheus metrics. Label `path` uses the ROUTE TEMPLATE (e.g. /api/catalog/{content_id}) — never the raw
# URL — to keep cardinality bounded.
_REQUESTS = Counter("tezkino_http_requests_total", "HTTP requests", ["method", "path", "status"])
_LATENCY = Histogram("tezkino_http_request_duration_seconds", "HTTP request latency (s)", ["method", "path"])


def _route_template(request: Request) -> str:
    route = request.scope.get("route")
    return getattr(route, "path", None) or "unmatched"


def metrics_response() -> Response:
    """Prometheus scrape endpoint payload (for GET /metrics)."""
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


async def request_context_middleware(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Attach a request id, time the request, emit one access line, echo X-Request-ID."""
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    request.state.request_id = request_id
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        elapsed = time.perf_counter() - start
        _record_metrics(request, 500, elapsed)
        logger.exception("%s %s -> ERROR (%.1fms) rid=%s", request.method, request.url.path, elapsed * 1000, request_id)
        raise
    elapsed = time.perf_counter() - start
    _record_metrics(request, response.status_code, elapsed)
    response.headers["X-Request-ID"] = request_id
    if request.url.path not in _QUIET_PATHS:
        logger.info(
            "%s %s -> %s (%.1fms) rid=%s",
            request.method,
            request.url.path,
            response.status_code,
            elapsed * 1000,
            request_id,
        )
    return response


def _record_metrics(request: Request, status: int, elapsed_s: float) -> None:
    if request.url.path == "/metrics":  # don't count the scrape itself
        return
    tmpl = _route_template(request)
    _REQUESTS.labels(request.method, tmpl, str(status)).inc()
    _LATENCY.labels(request.method, tmpl).observe(elapsed_s)


async def _ping(sessionmaker: async_sessionmaker[AsyncSession]) -> bool:
    try:
        async with sessionmaker() as session:
            await session.execute(text("SELECT 1"))
        return True
    except Exception:
        logger.warning("readiness ping failed", exc_info=True)
        return False


# Fail-soft fallback if the (cheap, non-raising) telegram snapshot somehow blows up — reported as degraded,
# never propagated into `all_ok`.
_TELEGRAM_UNKNOWN = {
    "status": "degraded",
    "token_configured": False,
    "pool_clients": 0,
    "pool_connected": False,
    "storage_channel": "unknown",
}


class StorageProbe(Protocol):
    """The storage-channel probe: `probe_storage_channel` (telegram.py) returns "ok" | "error" | "unknown"."""

    def __call__(self, *, force: bool = ...) -> Awaitable[str]: ...


async def check_readiness(
    db_sessionmaker: async_sessionmaker[AsyncSession] = async_session,
    core_sessionmaker: async_sessionmaker[AsyncSession] = core_async_session,
    telegram_probe: Callable[[], dict[str, Any]] | None = None,
    storage_probe: StorageProbe | None = None,
) -> tuple[bool, dict[str, Any]]:
    """Ping platform DB + core store; attach an informational Telegram snapshot.

    Returns ``(all_ok: bool, deps: dict)``. `all_ok` — the value `/readyz` fails closed (503) on — is derived
    from the DB + core store ONLY. The `deps["telegram"]` section is a structured, FAIL-SOFT status (see
    :func:`app.infrastructure.telegram.telegram_status`): a disconnected/absent Telegram side is surfaced as degraded but is
    deliberately NOT part of `all_ok`, because booting without Telegram is supported (tickets/admin/seed work).

    Before reading the snapshot we refresh the storage-channel status via `storage_probe`
    (:func:`app.infrastructure.telegram.probe_storage_channel`, non-force) so `storage_channel` reflects reality within the TTL
    (300s) rather than a frozen startup value. That refresh is FAIL-SOFT and TTL-gated (at most one ``get_chat``
    per 300s → no per-request MTProto call), never raises, and never feeds `all_ok`/503.

    `telegram_probe` and `storage_probe` are injection seams (defaults: the real cheap snapshot + the real probe,
    imported lazily to keep this module free of a pyrogram import).
    """
    db_ok = await _ping(db_sessionmaker)
    core_ok = await _ping(core_sessionmaker)

    if telegram_probe is None:
        from .telegram import telegram_status as _telegram_status  # lazy: avoid a pyrogram import at module load

        telegram_probe = _telegram_status
    if storage_probe is None:
        from .telegram import probe_storage_channel as _storage_probe  # lazy: same reason

        storage_probe = _storage_probe
    try:
        await storage_probe()  # refresh the TTL-cached storage-channel status so the snapshot isn't frozen
    except Exception:  # defensive: probe_storage_channel is contractually non-raising, but stay fail-soft
        logger.warning("telegram storage-channel refresh failed", exc_info=True)
    try:
        telegram = telegram_probe()
    except Exception:
        logger.warning("telegram readiness snapshot failed", exc_info=True)
        telegram = dict(_TELEGRAM_UNKNOWN)

    return (db_ok and core_ok), {
        "database": "ok" if db_ok else "error",
        "core_store": "ok" if core_ok else "error",
        "telegram": telegram,
    }
