"""
PyroTGFork MTProto client for Telegram interactions.

In the aiogram hybrid (docs/superpowers/specs/2026-07-18-aiogram-hybrid-bot-design.md) this client pool runs
with ``no_updates=True`` on EVERY client — it no longer consumes updates (aiogram owns the single ``getUpdates``
consumer for the bot token). It remains a called MTProto library: 2GB file forward/delete into the storage
channel, streaming/download, and entitlement ``get_chat_member``.
"""

from .patch import Client
from pyrogram.types import Message
from .config import get_settings
from pathlib import Path
import asyncio
import logging
import time


settings = get_settings()

# Absolute path for session files
BASE_DIR = Path(__file__).resolve().parent.parent
SESSION_DIR = BASE_DIR / "session"


def get_session_name(index: int) -> str:
    return str(SESSION_DIR / f"bot_{index}")


# Build a pool: main token first, then any helper tokens
tokens = settings.all_bot_tokens
clients = []

for i, token in enumerate(tokens):
    client = Client(
        name=get_session_name(i),
        api_id=settings.telegram_api_id,
        api_hash=settings.telegram_api_hash,
        bot_token=token,
        ipv6=False,
        max_concurrent_transmissions=settings.telegram_client_concurrency,
        no_updates=True,  # aiogram owns updates; pyrotgfork is a call-only MTProto library
    )
    client.pool_index = i  # custom attr for logging
    clients.append(client)


# MTProto call client — message fetching, storage forward/delete, entitlement membership.
# Placeholder when credentials are missing (code can land; play/File-Manager forward need the real pool).
class _DisconnectedClient:
    is_connected = False

    async def get_messages(self, *args, **kwargs):
        raise RuntimeError("Telegram client not configured")

    async def delete_messages(self, *args, **kwargs):
        raise RuntimeError("Telegram client not configured")

    async def copy_message(self, *args, **kwargs):
        raise RuntimeError("Telegram client not configured")

    async def get_chat_member(self, *args, **kwargs):
        # Entitlement membership check (ADR-011) fails closed when the client isn't configured.
        raise RuntimeError("Telegram client not configured")

    async def get_chat(self, *args, **kwargs):
        # Storage-channel readiness probe raises when unconfigured (probe guards on is_connected first).
        raise RuntimeError("Telegram client not configured")


tg_client = clients[0] if clients else _DisconnectedClient()


# ── lifecycle helpers ────────────────────────────────────────────────
logger = logging.getLogger(__name__)


async def start_one_client(i, c):
    try:
        await c.start()
        me = await c.get_me()
        label = "Main" if i == 0 else "Helper"
        logger.info("Client %d (%s) started → @%s", i, label, me.username)
    except Exception as e:
        logger.error("Client %d failed to start: %s", i, e)


async def start_all_clients():
    logger.info("Starting %d Telegram client(s)...", len(clients))
    await asyncio.gather(*(start_one_client(i, c) for i, c in enumerate(clients)))


async def stop_one_client(c):
    try:
        if c.is_connected:
            await c.stop()
    except Exception:
        pass


async def stop_all_clients():
    await asyncio.gather(*(stop_one_client(c) for c in clients))


# ── readiness / preflight (observability) ────────────────────────────
# The storage-channel probe is the ONLY heavy call here (one get_chat). It is TTL-cached so /readyz never
# triggers an MTProto call on the hot path (rate-limit risk); it is warmed once at startup by the lifespan.
_STORAGE_PROBE_TTL_SEC = 300.0
# status: "unknown" (never successfully probed) | "ok" | "error"; checked_at is a monotonic timestamp.
_storage_probe: dict = {"status": "unknown", "checked_at": 0.0}


async def probe_storage_channel(*, force: bool = False) -> str:
    """Best-effort reachability probe of the storage channel via one cached ``get_chat``.

    Returns ``"ok" | "error" | "unknown"``. Cheap on the hot path: inside the TTL window it returns the last
    cached result without any MTProto call. ``force=True`` (used at startup) bypasses the TTL to warm the cache.
    Never raises — a failed probe is recorded as ``"error"``, an unconnected pool leaves the prior/``"unknown"``
    value untouched. This is informational only and must never fail-close a readiness check.
    """
    now = time.monotonic()
    fresh = (now - _storage_probe["checked_at"]) < _STORAGE_PROBE_TTL_SEC
    if not force and fresh and _storage_probe["status"] != "unknown":
        return _storage_probe["status"]
    if not getattr(tg_client, "is_connected", False):
        # Don't attempt get_chat on a disconnected client; keep whatever we last knew (often "unknown").
        return _storage_probe["status"]
    try:
        await tg_client.get_chat(settings.telegram_storage_channel_id)
        _storage_probe.update(status="ok", checked_at=now)
    except Exception:
        logger.warning("storage-channel preflight probe failed", exc_info=True)
        _storage_probe.update(status="error", checked_at=now)
    return _storage_probe["status"]


def telegram_status() -> dict:
    """Cheap, synchronous snapshot of Telegram-side readiness — no MTProto calls, never raises.

    Informational/degraded semantics (fail-soft): the funnel is allowed to be absent (boot-without-Telegram),
    so this never asserts health, it only reports it. ``storage_channel`` reflects the last TTL-cached
    :func:`probe_storage_channel` result — warmed at startup and refreshed by ``/readyz`` within the 300s TTL.

    ``status``:
      - ``"disabled"`` — no bot token configured (Telegram intentionally off; tickets/admin/seed still work).
      - ``"ok"``       — token configured and at least one pool client reports ``is_connected``.
      - ``"degraded"`` — token configured but no pool client is connected (play/forward impaired).
    """
    token_configured = bool(settings.all_bot_tokens)
    pool_clients = len(clients)
    pool_connected = any(getattr(c, "is_connected", False) for c in clients)
    if not token_configured:
        status = "disabled"
    elif pool_connected:
        status = "ok"
    else:
        status = "degraded"
    return {
        "status": status,
        "token_configured": token_configured,
        "pool_clients": pool_clients,
        "pool_connected": pool_connected,
        "storage_channel": _storage_probe["status"],
    }


async def start_telegram_client():
    """Called from app lifespan — starts the full pool."""
    await start_all_clients()


async def stop_telegram_client():
    """Called from app lifespan — stops the full pool."""
    await stop_all_clients()


# ── convenience helpers (always use tg_client) ───────────────────────


async def get_message_from_channel(message_id: int) -> Message:
    """Get a message from the storage channel by ID."""
    return await tg_client.get_messages(
        settings.telegram_storage_channel_id,
        message_id,
    )


async def forward_to_storage_channel(from_chat_id: int, message_id: int) -> Message:
    """Copy a message into the storage channel by (chat_id, message_id) via MTProto.

    Called from the aiogram file-upload handler: aiogram receives the upload (Bot API, ≤20MB visibility) but the
    actual copy of the file (up to 2GB) goes through this pyrotgfork client. Works purely by IDs so no pyrogram
    ``Message`` object is required — an aiogram ``Message`` only needs to yield ``chat.id`` + ``message_id``.
    """
    return await tg_client.copy_message(
        chat_id=settings.telegram_storage_channel_id,
        from_chat_id=from_chat_id,
        message_id=message_id,
    )


async def delete_from_storage_channel(message_ids: int | list[int]) -> bool:
    """Delete message(s) from the storage channel."""
    try:
        await tg_client.delete_messages(
            settings.telegram_storage_channel_id,
            message_ids,
        )
        return True
    except Exception:
        return False
