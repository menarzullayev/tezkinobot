"""Observability: request-id + access-log middleware, and readiness checks (production-readiness).

- `request_context_middleware`: assigns/propagates an `X-Request-ID`, times each request, logs one access
  line (method, path, status, duration, request-id). Infra-probe paths are kept quiet.
- `check_readiness`: pings the platform DB AND the core store, returning per-dependency status so `/readyz`
  can fail closed (503) when a dependency is down. Liveness (`/livez`) stays dependency-free.
"""

import logging
import time
import uuid

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from sqlalchemy import text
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


def _route_template(request) -> str:
    route = request.scope.get("route")
    return getattr(route, "path", None) or "unmatched"


def metrics_response() -> Response:
    """Prometheus scrape endpoint payload (for GET /metrics)."""
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


async def request_context_middleware(request, call_next):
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


def _record_metrics(request, status: int, elapsed_s: float) -> None:
    if request.url.path == "/metrics":  # don't count the scrape itself
        return
    tmpl = _route_template(request)
    _REQUESTS.labels(request.method, tmpl, str(status)).inc()
    _LATENCY.labels(request.method, tmpl).observe(elapsed_s)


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
