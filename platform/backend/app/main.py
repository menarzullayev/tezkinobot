"""
FastAPI main application with Telegram MTProto client lifecycle.
"""

import logging
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any, cast

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.types import ExceptionHandler


from app.infrastructure.logging_asgi import RequestLogContext
from app.infrastructure.logging_setup import configure_logging

configure_logging(os.getenv("LOG_LEVEL", "INFO"))
# Keep pyrogram chatty at INFO regardless of the root level (existing behavior).
logging.getLogger("pyrogram").setLevel(logging.INFO)

# aiogram command bot — the single Telegram update consumer (funnel + File Manager). pyrotgfork (imported via
# .telegram) runs no_updates and only serves MTProto calls (2GB forward/delete, streaming, entitlement).
import asyncio

import httpx

from aiogram import Bot, Dispatcher
from sqlalchemy.ext.asyncio import AsyncSession

from app.presentation.api.deps.client_ip import client_ip_key
from .config import get_settings
from app.infrastructure.core_store import init_core_schema
from app.infrastructure.error_reporting import init_error_reporting
from app.infrastructure import heartbeat
from app.infrastructure.ops_server import start_ops_server
from app.infrastructure.database import async_session, get_db, init_db
from app.infrastructure.observability import check_readiness, metrics_response, request_context_middleware
from app.modules.access_entitlement.infrastructure.public_titles import seed_public_titles
from .presentation.api.routers import (
    admin_catalog_router,
    admin_complaints_router,
    auth_router,
    catalog_router,
    complaints_router,
    files_router,
    folders_router,
    promo_admin_router,
    public_stream_router,
    streaming_router,
    tv_router,
)
from app.modules.notifications.presentation.admin_notify import router as admin_notify_router
from .presentation.api.engagement import catalog_engagement_router, me_engagement_router
from .presentation.api.me import router as me_router
from .presentation.api.public_stream import public_health_payload
from app.infrastructure.telegram import (
    probe_storage_channel,
    start_telegram_client,
    stop_telegram_client,
    telegram_status,
)
from .presentation.bot import build_bot, build_dispatcher
from .presentation.bot.gate_slot_health import check_rights_on_startup
from app.infrastructure.workers import DEFAULT_JOBS, BackgroundWorkers

settings = get_settings()
init_error_reporting(settings.sentry_dsn or None, settings.environment)

# Rate limiter — SEC4 trusted-proxy / CF-Connecting-IP aware (see client_ip.py)
limiter = Limiter(key_func=client_ip_key)

logger = logging.getLogger(__name__)

# In-process periodic background jobs (started/stopped in the lifespan)
background_workers = BackgroundWorkers()


# Polling supervision. Logging a dead poller is not enough: the process keeps serving HTTP, so systemd sees a
# healthy unit and never restarts it, and the bot stays offline indefinitely. That is exactly what happened on
# the 2026-07-20 power cut — the box booted, DNS was not up yet, `getUpdates` failed with
# "Temporary failure in name resolution" 5s after start, and the bot was dead for ~18 minutes under an
# `active (running)` unit. The MTProto pool survived the same outage purely because pyrogram retries internally.
#
# So: retry in-process first (a blip must not take the streaming API down with it), and if the outage outlives
# the budget, exit so systemd restarts the whole unit. The unit's StartLimit* then bounds a genuinely broken
# config (e.g. a revoked token) instead of letting it restart forever.
_POLL_BACKOFF_S = (2, 5, 15, 30, 60)
_POLL_MAX_ATTEMPTS = 12  # ~5.5 min of retrying before handing over to systemd
_POLL_HEALTHY_AFTER_S = 60.0  # polling this long counts as healthy; a later death restarts the budget


def _request_process_exit() -> None:
    """Ask uvicorn to shut down, so systemd's Restart=always can bring the unit back cleanly.

    SIGTERM (not os._exit) so the lifespan still runs: the MTProto pool and the aiogram session get closed,
    which avoids a `getUpdates Conflict` against ourselves on the next start.
    """
    import signal

    os.kill(os.getpid(), signal.SIGTERM)


async def _check_rights_safely(bot: Bot) -> None:
    try:
        await check_rights_on_startup(bot)
    except Exception:
        logger.warning("gate slot rights check at startup failed", exc_info=True)


async def _supervised_polling(dp: Dispatcher, bot: Bot) -> None:
    """Run aiogram polling forever, surviving transient network loss.

    `start_polling` returning at all is abnormal — it is an infinite loop by contract — so both an exception
    and a clean return are treated as an outage and retried.
    """
    import time

    attempt = 0
    while True:
        started = time.monotonic()
        outcome: str
        try:
            # drop_pending_updates: never replay a backlog accumulated while we were offline.
            await dp.start_polling(bot, handle_signals=False, drop_pending_updates=True)
            outcome = "returned without error"
        except asyncio.CancelledError:
            raise  # expected on shutdown — do not retry
        except Exception as exc:
            outcome = repr(exc)

        # A long healthy run followed by a blip is not the same as failing to start at all.
        if time.monotonic() - started >= _POLL_HEALTHY_AFTER_S:
            attempt = 0
        attempt += 1

        if attempt >= _POLL_MAX_ATTEMPTS:
            logger.critical(
                "aiogram polling failed %s times — bot is OFFLINE, exiting so systemd restarts the unit: %s",
                attempt,
                outcome,
            )
            _request_process_exit()
            return

        delay = _POLL_BACKOFF_S[min(attempt - 1, len(_POLL_BACKOFF_S) - 1)]
        logger.error(
            "aiogram polling stopped (attempt %s/%s) — bot OFFLINE, retrying in %ss: %s",
            attempt,
            _POLL_MAX_ATTEMPTS,
            delay,
            outcome,
        )
        await asyncio.sleep(delay)


def _log_polling_exit(task: asyncio.Task[None]) -> None:
    """Backstop: the supervisor itself should never die. Quiet on the expected shutdown cancellation."""
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        logger.critical("polling supervisor crashed — bot is OFFLINE: %r", exc)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Application lifespan - init DBs, start background workers + Telegram client."""
    logger.info("Starting Tezkino Backend...")
    await init_db()
    await init_core_schema()  # H4-f: alembic head (TEZKINO_SCHEMA_MODE=create_all escape)
    logger.info("Databases initialized (platform + core store)")

    # H1: ensure platform AccountProjection rows are mirrored into core.users (idempotent).
    try:
        from app.modules.identity_auth.infrastructure.core_identity import backfill_platform_users_to_core

        mirrored = await backfill_platform_users_to_core()
        if mirrored:
            logger.info("H1 identity backfill: mirrored %s platform users → core", mirrored)
    except Exception:
        logger.exception("H1 identity backfill skipped due to error")

    async with async_session() as db:
        await seed_public_titles(db)

    background_workers.start(DEFAULT_JOBS)

    # Telegram is required for play/bot; allow boot without it so tickets/admin/seed land.
    # pyrotgfork pool = MTProto calls (streaming, storage forward/delete, entitlement) — needs full API creds.
    if settings.telegram_api_id and settings.telegram_bot_token and settings.telegram_api_hash:
        try:
            await start_telegram_client()
            logger.info("pyrotgfork MTProto pool started (no_updates — call-only)")
        except Exception as e:
            logger.error("pyrotgfork pool failed to start (play/forward unavailable): %s", e)
        # Warm the storage-channel readiness cache once (one get_chat) so /readyz reports it without a
        # per-request MTProto call. Best-effort — a failed probe just leaves storage=error/unknown.
        try:
            await probe_storage_channel(force=True)
        except Exception:  # noqa: S110
            pass
    else:
        logger.warning(
            "Telegram credentials incomplete — skipping MTProto start (public index / ticket still available)"
        )

    # A gate channel with an ID but no link: viewers are asked to join a chat they cannot open (the gate would never
    # release them). Logged so the misconfiguration is visible at startup; the admin diagnostics show it too.
    if settings.entitlement_channel_id and not settings.entitlement_channel_url:
        logger.warning(
            "ENTITLEMENT_CHANNEL_ID is set but ENTITLEMENT_CHANNEL_URL is empty: viewers cannot open the gate channel"
        )

    # One-line preflight so a silently-down funnel is visible at startup. Booleans/counts only — never the token.
    _tg = telegram_status()
    logger.info(
        "telegram preflight: token=%s pool=%s/%s storage=%s",
        _tg["token_configured"],
        _tg["pool_connected"],
        _tg["pool_clients"],
        _tg["storage_channel"],
    )

    # aiogram command bot = the single update consumer (funnel + File Manager). Needs only the bot token.
    aiogram_bot = build_bot()  # None when no token
    aiogram_task: asyncio.Task[None] | None = None
    rights_check: asyncio.Task[None] | None = None
    if aiogram_bot is not None:
        dp = build_dispatcher()
        # Supervised: a dead poller (bad token, `Conflict: terminated by other getUpdates`, or a network/DNS
        # outage like the one after the 2026-07-20 power cut) is retried in-process, then escalated to systemd.
        aiogram_task = asyncio.create_task(
            _supervised_polling(dp, aiogram_bot),
            name="aiogram-polling",
        )
        aiogram_task.add_done_callback(_log_polling_exit)
        # Slots whose rights were lost while the bot was offline are switched off once, at startup.
        rights_check = asyncio.create_task(_check_rights_safely(aiogram_bot), name="gate-slot-rights")
        logger.info("aiogram command bot polling started (funnel + File Manager)")

    heartbeat_client = httpx.AsyncClient(timeout=10)
    heartbeat_task = asyncio.create_task(
        heartbeat.run(
            heartbeat.Beat(settings.hc_ping_key, "tezkinobot-app", heartbeat_client),
            lambda: heartbeat.telegram_answers(aiogram_bot),
        ),
        name="heartbeat",
    )
    ops_task = start_ops_server(settings.ops_port)
    yield

    heartbeat_task.cancel()
    await heartbeat_client.aclose()
    if ops_task is not None:
        ops_task.cancel()
    if rights_check is not None:
        rights_check.cancel()
    logger.info("Shutting down...")
    await background_workers.stop()
    if aiogram_task is not None and aiogram_bot is not None:
        aiogram_task.cancel()
        try:
            await aiogram_task
        except asyncio.CancelledError, Exception:  # noqa: S110
            pass
        try:
            await aiogram_bot.session.close()
        except Exception:  # noqa: S110
            pass
        logger.info("aiogram command bot stopped")
    try:
        await stop_telegram_client()
    except Exception:  # noqa: S110
        pass
    logger.info("pyrotgfork MTProto pool stopped")


app = FastAPI(
    title="Tezkino API",
    description="Tezkino library (JWT) + public cinema HMAC stream (MTProto)",
    version="1.0.0",
    lifespan=lifespan,
)

# Add rate limiter to app state
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, cast(ExceptionHandler, _rate_limit_exceeded_handler))

# CORS — cinema + library; localhost only outside production (SEC18).
# Cloudflare Pages project `tezkino` also serves production at tezkino.pages.dev and
# per-deploy previews at https://<hash>.tezkino.pages.dev — those must reach the API too.
allowed_origins = {
    settings.web_base_url,
    "https://tezkino.bugvector.uz",
    "https://tezkino.pages.dev",
    "https://library.bugvector.uz",
    "https://library.tezkino.bugvector.uz",
}
if settings.environment != "production":
    allowed_origins.update(
        {
            "http://localhost:3000",
            "http://localhost:5173",
            "http://127.0.0.1:3000",
            "http://127.0.0.1:5173",
        }
    )
if settings.cors_origins_str:
    for origin in settings.cors_origins_str.split(","):
        origin = origin.strip()
        if origin:
            allowed_origins.add(origin)
allowed_origins.discard("")

# Preview deploys: https://e1019206.tezkino.pages.dev (lowercase hex + project name).
_PAGES_PREVIEW_ORIGIN_RE = r"https://[a-z0-9]+\.tezkino\.pages\.dev"

app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(allowed_origins),
    allow_origin_regex=_PAGES_PREVIEW_ORIGIN_RE,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    # X-Telegram-Init-Data carries the Mini-App viewer identity (ADR-011 §4) and MUST be listed: the browser
    # preflights any request that sets it, and an unlisted header makes CORSMiddleware answer 400 — favorites,
    # resume and /v1/ticket all fail before reaching a route. Same-origin nginx never preflighted, so this only
    # became reachable once the cinema SPA moved to a separate origin (Pages → api.bugvector.uz).
    allow_headers=["Authorization", "Content-Type", "Accept", "Range", "X-Telegram-Init-Data"],
    expose_headers=["Content-Range", "Accept-Ranges", "Content-Length"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Add security headers to all responses."""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


# Request-id + access logging (observability). Registered as an HTTP middleware.
app.middleware("http")(request_context_middleware)
# Request context (structlog contextvars) for every log line of the request; outermost, so it binds first.
app.add_middleware(RequestLogContext)


# Include routers — /v1/* before SPA catch-all
app.include_router(public_stream_router)
app.include_router(me_router)  # /api/me — authed (initData) favorites + resume + notif prefs/follows (EP-2/EP-4)
app.include_router(me_engagement_router)  # /api/me/votes + comments delete/report
app.include_router(admin_notify_router, prefix="/api")  # /api/admin/notify — EP-4 admin triggers (ADMIN_TOKEN)
app.include_router(auth_router, prefix="/api")
app.include_router(files_router, prefix="/api")
app.include_router(folders_router, prefix="/api")
app.include_router(streaming_router, prefix="/api")
app.include_router(tv_router, prefix="/api")
app.include_router(catalog_router, prefix="/api")
app.include_router(catalog_engagement_router, prefix="/api")  # /api/catalog/{id}/engagement|comments
app.include_router(admin_catalog_router, prefix="/api")
app.include_router(promo_admin_router, prefix="/api")
app.include_router(complaints_router, prefix="/api")
app.include_router(admin_complaints_router, prefix="/api")


@app.get("/metrics", response_model=None)
async def metrics() -> Response:
    """Prometheus metrics (request counts + latency by route template). Scrape target."""
    return metrics_response()


@app.get("/livez", response_model=None)
async def livez() -> dict[str, str]:
    """Liveness — process is up (no dependencies). For infra restart probes."""
    return {"status": "ok"}


@app.get("/readyz", response_model=None)
async def readyz() -> JSONResponse | dict[str, Any]:
    """Readiness — platform DB + core store reachable. 503 (fail-closed) if either is down.

    The `dependencies.telegram` section (token/pool/storage) is informational and fail-soft: a degraded or
    absent Telegram side never drives the 503 (boot-without-Telegram is supported).
    """
    ok, deps = await check_readiness()
    if not ok:
        return JSONResponse(status_code=503, content={"status": "unready", "dependencies": deps})
    return {"status": "ready", "dependencies": deps}


@app.get("/health", response_model=None)
async def health(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Health for tunnel/ops; lists public cinema title ids."""
    return await public_health_payload(db)


# Mount static files (assets) when baked into image
if os.path.exists("app/static/assets"):
    app.mount("/assets", StaticFiles(directory="app/static/assets"), name="assets")


@app.get("/{full_path:path}", response_model=None)
async def serve_spa(full_path: str) -> Response | dict[str, str]:
    """Serve the React SPA for any non-API routes."""
    if full_path == "api" or full_path.startswith(("api/", "v1/")):
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="API Endpoint not found")

    static_file_path = f"app/static/{full_path}"
    if os.path.exists(static_file_path) and os.path.isfile(static_file_path):
        return FileResponse(static_file_path)

    if os.path.exists("app/static/index.html"):
        return FileResponse("app/static/index.html")

    return {"message": "Backend running. Frontend not built/mounted (dev mode)."}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.server_host,
        port=settings.server_port,
        reload=True,
    )
