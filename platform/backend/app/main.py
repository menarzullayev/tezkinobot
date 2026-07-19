"""
FastAPI main application with Telegram MTProto client lifecycle.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Depends
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
import os


def configure_logging() -> None:
    """Set up root logging so the app's INFO logs actually surface in production.

    Uvicorn configures only its own `uvicorn.*` loggers (propagate=False) and never the root
    logger, so without this the `tezkino.access` access-log line and background-worker INFO logs
    fall through to Python's last-resort handler (WARNING) and are silently dropped. Driven by
    the LOG_LEVEL env var (default INFO). Idempotent: if the root logger already has handlers
    (e.g. a prior config or a re-import) we only realign the level instead of stacking a second
    handler, so log lines are never duplicated.
    """
    level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    root = logging.getLogger()
    if root.handlers:
        root.setLevel(level)
    else:
        logging.basicConfig(
            level=level,
            format="%(asctime)s %(levelname)s %(name)s %(message)s",
        )
    # Keep pyrogram chatty at INFO regardless of the root level (existing behavior).
    logging.getLogger("pyrogram").setLevel(logging.INFO)


configure_logging()

from .config import get_settings
from .database import init_db, async_session, get_db
from .telegram import start_telegram_client, stop_telegram_client, probe_storage_channel, telegram_status
from .public_titles import seed_public_titles
from .routers import (
    files_router,
    folders_router,
    streaming_router,
    auth_router,
    tv_router,
    public_stream_router,
    catalog_router,
    admin_catalog_router,
    promo_admin_router,
    complaints_router,
    admin_complaints_router,
)
from .routers.public_stream import public_health_payload
from .routers.me import router as me_router
from .routers.admin_notify import router as admin_notify_router
from .observability import check_readiness, metrics_response, request_context_middleware
from .core_store import init_core_schema
from .workers import BackgroundWorkers, DEFAULT_JOBS
from sqlalchemy.ext.asyncio import AsyncSession

# aiogram command bot — the single Telegram update consumer (funnel + File Manager). pyrotgfork (imported via
# .telegram) runs no_updates and only serves MTProto calls (2GB forward/delete, streaming, entitlement).
import asyncio

from .tgbot import build_bot, build_dispatcher

settings = get_settings()

# Rate limiter - uses IP address by default
limiter = Limiter(key_func=get_remote_address)

logger = logging.getLogger(__name__)

# In-process periodic background jobs (started/stopped in the lifespan)
background_workers = BackgroundWorkers()


def _log_polling_exit(task: "asyncio.Task") -> None:
    """Done-callback for the aiogram polling task: log any abnormal termination (loud), stay quiet on a clean
    shutdown cancellation. Makes a silent bot outage (bad token / getUpdates Conflict) visible in the logs."""
    if task.cancelled():
        return  # expected on shutdown
    exc = task.exception()
    if exc is not None:
        logger.error("aiogram polling stopped unexpectedly — bot is OFFLINE: %r", exc)
    else:
        logger.warning("aiogram polling ended without error (unexpected) — bot is OFFLINE")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan - init DBs, start background workers + Telegram client."""
    logger.info("Starting Tezkino Backend...")
    await init_db()
    await init_core_schema()  # Catalog module reads the separate core store (dev create_all; prod: core alembic)
    logger.info("Databases initialized (platform + core store)")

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
        except Exception:  # noqa: BLE001
            pass
    else:
        logger.warning(
            "Telegram credentials incomplete — skipping MTProto start (public index / ticket still available)"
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
    aiogram_task: asyncio.Task | None = None
    if aiogram_bot is not None:
        dp = build_dispatcher()
        # drop_pending_updates: don't replay a backlog accumulated while the bot was offline.
        aiogram_task = asyncio.create_task(
            dp.start_polling(aiogram_bot, handle_signals=False, drop_pending_updates=True),
            name="aiogram-polling",
        )
        # Surface abnormal death (bad token, or `Conflict: terminated by other getUpdates` — the coexistence
        # failure this hybrid is engineered to avoid). Without this the task dies and HTTP keeps serving with
        # the bot silently offline. Clean shutdown cancellation is expected and stays quiet.
        aiogram_task.add_done_callback(_log_polling_exit)
        logger.info("aiogram command bot polling started (funnel + File Manager)")

    yield

    logger.info("Shutting down...")
    await background_workers.stop()
    if aiogram_task is not None:
        aiogram_task.cancel()
        try:
            await aiogram_task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
        try:
            await aiogram_bot.session.close()
        except Exception:  # noqa: BLE001
            pass
        logger.info("aiogram command bot stopped")
    try:
        await stop_telegram_client()
    except Exception:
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
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# CORS — cinema + library + local Vite defaults
allowed_origins = {
    settings.web_base_url,
    "https://tezkino.bugvector.uz",
    "https://library.bugvector.uz",
    "https://library.tezkino.bugvector.uz",
    "http://localhost:3000",
    "http://localhost:5173",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:5173",
}
if settings.cors_origins_str:
    for origin in settings.cors_origins_str.split(","):
        origin = origin.strip()
        if origin:
            allowed_origins.add(origin)
allowed_origins.discard("")

app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(allowed_origins),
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
async def add_security_headers(request: Request, call_next):
    """Add security headers to all responses."""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


# Request-id + access logging (observability). Registered as an HTTP middleware.
app.middleware("http")(request_context_middleware)


# Include routers — /v1/* before SPA catch-all
app.include_router(public_stream_router)
app.include_router(me_router)  # /api/me — authed (initData) favorites + resume + notif prefs/follows (EP-2/EP-4)
app.include_router(admin_notify_router, prefix="/api")  # /api/admin/notify — EP-4 admin triggers (ADMIN_TOKEN)
app.include_router(auth_router, prefix="/api")
app.include_router(files_router, prefix="/api")
app.include_router(folders_router, prefix="/api")
app.include_router(streaming_router, prefix="/api")
app.include_router(tv_router, prefix="/api")
app.include_router(catalog_router, prefix="/api")
app.include_router(admin_catalog_router, prefix="/api")
app.include_router(promo_admin_router, prefix="/api")
app.include_router(complaints_router, prefix="/api")
app.include_router(admin_complaints_router, prefix="/api")


@app.get("/metrics")
async def metrics():
    """Prometheus metrics (request counts + latency by route template). Scrape target."""
    return metrics_response()


@app.get("/livez")
async def livez():
    """Liveness — process is up (no dependencies). For infra restart probes."""
    return {"status": "ok"}


@app.get("/readyz")
async def readyz():
    """Readiness — platform DB + core store reachable. 503 (fail-closed) if either is down.

    The `dependencies.telegram` section (token/pool/storage) is informational and fail-soft: a degraded or
    absent Telegram side never drives the 503 (boot-without-Telegram is supported).
    """
    ok, deps = await check_readiness()
    if not ok:
        return JSONResponse(status_code=503, content={"status": "unready", "dependencies": deps})
    return {"status": "ready", "dependencies": deps}


@app.get("/health")
async def health(db: AsyncSession = Depends(get_db)):
    """Health for tunnel/ops; lists public cinema title ids."""
    return await public_health_payload(db)


# Mount static files (assets) when baked into image
if os.path.exists("app/static/assets"):
    app.mount("/assets", StaticFiles(directory="app/static/assets"), name="assets")


@app.get("/{full_path:path}")
async def serve_spa(full_path: str):
    """Serve the React SPA for any non-API routes."""
    if full_path == "api" or full_path.startswith("api/") or full_path.startswith("v1/"):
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
