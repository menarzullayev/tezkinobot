"""Observability: request-id + access-log middleware, and readiness checks (production-readiness).

- `request_context_middleware`: assigns/propagates an `X-Request-ID`, times each request, logs one access
  line (method, path, status, duration, request-id). Infra-probe paths are kept quiet.
- `check_readiness`: pings the platform DB AND the core store, returning per-dependency status so `/readyz`
  can fail closed (503) when a dependency is down. Liveness (`/livez`) stays dependency-free.
"""

import logging
import time
import uuid

from sqlalchemy import text

from .core_store import core_async_session
from .database import async_session

logger = logging.getLogger("tezkino.access")

# Infra-polled paths — don't spam the access log with probe traffic.
_QUIET_PATHS = {"/livez", "/readyz", "/health"}


async def request_context_middleware(request, call_next):
    """Attach a request id, time the request, emit one access line, echo X-Request-ID."""
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    request.state.request_id = request_id
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        duration_ms = (time.perf_counter() - start) * 1000
        logger.exception("%s %s -> ERROR (%.1fms) rid=%s", request.method, request.url.path, duration_ms, request_id)
        raise
    duration_ms = (time.perf_counter() - start) * 1000
    response.headers["X-Request-ID"] = request_id
    if request.url.path not in _QUIET_PATHS:
        logger.info(
            "%s %s -> %s (%.1fms) rid=%s",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
            request_id,
        )
    return response


async def _ping(sessionmaker) -> bool:
    try:
        async with sessionmaker() as session:
            await session.execute(text("SELECT 1"))
        return True
    except Exception:
        logger.warning("readiness ping failed", exc_info=True)
        return False


async def check_readiness(db_sessionmaker=async_session, core_sessionmaker=core_async_session):
    """Ping platform DB + core store. Returns (all_ok: bool, {dependency: 'ok'|'error'})."""
    db_ok = await _ping(db_sessionmaker)
    core_ok = await _ping(core_sessionmaker)
    return (db_ok and core_ok), {
        "database": "ok" if db_ok else "error",
        "core_store": "ok" if core_ok else "error",
    }
