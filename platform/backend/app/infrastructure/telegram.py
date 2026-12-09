"""
PyroTGFork MTProto client for Telegram interactions.

In the aiogram hybrid (docs/superpowers/specs/2026-07-18-aiogram-hybrid-bot-design.md) this client pool runs
with ``no_updates=True`` on EVERY client — it no longer consumes updates (aiogram owns the single ``getUpdates``
consumer for the bot token). It remains a called MTProto library: 2GB file forward/delete into the storage
channel, streaming/download, and entitlement ``get_chat_member``.
"""

import asyncio
import logging
import time
from pathlib import Path
from typing import Any, NoReturn, cast

from pyrogram.types import Message

from app.config import get_settings
from .patch import Client
from .tg_resilience import forward_breaker, messages_breaker, resilient_call

settings = get_settings()

# Absolute path for session files
# app/infrastructure/telegram.py -> app/infrastructure -> app -> backend (session files live beside it).
BASE_DIR = Path(__file__).resolve().parents[2]
SESSION_DIR = BASE_DIR / "session"


def get_session_name(index: int) -> str:
    return str(SESSION_DIR / f"bot_{index}")


# The pool is built LAZILY, inside the running event loop — see build_clients() / start_all_clients().
#
# pyrotgfork >= 2.2 binds asyncio primitives when the Client is CONSTRUCTED. Building the pool here, at
# import time, attaches them to whatever loop happens to exist then; `await client.start()` later runs on
# uvicorn's lifespan loop and raises "got Future attached to a different loop", leaving MTProto degraded
# (no playback, no storage forward) while the app otherwise boots fine — a silent, easy-to-misread failure.
# Pyrogram 2.0.x tolerated import-time construction, which is why this only appeared once the pinned fork
# from the lock file was actually installed.
clients: list[Client] = []


def build_clients() -> list[Client]:
    """Construct the pool: main token first, then helper tokens.

    MUST be called from inside the running event loop (see the module note above).
    """
    built: list[Client] = []
    for i, token in enumerate(settings.all_bot_tokens):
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
        client.flood_until = 0.0  # monotonic ts until which this client is in FloodWait cooldown (0 = available)
        built.append(client)
    return built


# MTProto call client — message fetching, storage forward/delete, entitlement membership.
# Placeholder when credentials are missing (code can land; play/File-Manager forward need the real pool).
class _DisconnectedClient:
    is_connected = False

    async def get_messages(self, *args: Any, **kwargs: Any) -> NoReturn:
        raise RuntimeError("Telegram client not configured")

    async def delete_messages(self, *args: Any, **kwargs: Any) -> NoReturn:
        raise RuntimeError("Telegram client not configured")

    async def copy_message(self, *args: Any, **kwargs: Any) -> NoReturn:
        raise RuntimeError("Telegram client not configured")

    async def get_chat_member(self, *args: Any, **kwargs: Any) -> NoReturn:
        # Entitlement membership check (ADR-011) fails closed when the client isn't configured.
        raise RuntimeError("Telegram client not configured")

    async def get_chat(self, *args: Any, **kwargs: Any) -> NoReturn:
        # Storage-channel readiness probe raises when unconfigured (probe guards on is_connected first).
        raise RuntimeError("Telegram client not configured")


_disconnected = _DisconnectedClient()


class _MainClientProxy:
    """Stable module-level handle for the main pool client (``clients[0]``).

    The pool no longer exists at import time, but several modules bind ``from .telegram import tg_client`` at
    import — rebinding a module global afterwards would leave them holding the stale stub. This proxy is that
    stable object: every attribute access resolves against the live pool, falling back to the disconnected
    stub while the pool is empty (so callers keep their fail-closed behaviour).
    """

    def __getattr__(self, name: str) -> Any:
        return getattr(clients[0] if clients else _disconnected, name)

    def __setattr__(self, name: str, value: Any) -> None:  # mark_flood_wait() writes flood_until through this handle
        setattr(clients[0] if clients else _disconnected, name, value)


tg_client = _MainClientProxy()

logger = logging.getLogger(__name__)


# ── FloodWait-aware pool cooldown (Quick-win #3a) ────────────────────
# Pyrogram raises FloodWait when a client is rate-limited (e.g. during a 2GB stream on client[0]). Without a
# cooldown the pool keeps hammering that same client. We stamp a per-client ``flood_until`` monotonic deadline
# so callers (streaming, forward/fetch) can SKIP a cooling client while healthy peers keep serving. When only
# one client exists the cooldown still helps: the caller backs off until it clears instead of tight-looping.
_FLOOD_COOLDOWN_BUFFER_SEC = 1.0  # small pad so we don't re-hit the same FloodWait right at the boundary


def mark_flood_wait(client: Any, seconds: float) -> None:
    """Record a FloodWait cooldown on a pool client. Extends (never shortens) any existing cooldown."""
    until = time.monotonic() + max(0.0, float(seconds)) + _FLOOD_COOLDOWN_BUFFER_SEC
    client.flood_until = max(getattr(client, "flood_until", 0.0), until)
    logger.warning("client %s FloodWait cooldown %.1fs", getattr(client, "pool_index", "?"), seconds)


def client_cooldown_remaining(client: Any) -> float:
    """Seconds until ``client`` leaves FloodWait cooldown (0.0 == available now)."""
    return max(0.0, getattr(client, "flood_until", 0.0) - time.monotonic())


def available_clients() -> list[Client]:
    """Pool clients NOT currently in FloodWait cooldown, in pool order (empty if every client is cooling)."""
    return [c for c in clients if client_cooldown_remaining(c) <= 0.0]


# ── lifecycle helpers ────────────────────────────────────────────────


async def start_one_client(i: int, c: Client) -> None:
    try:
        await c.start()
        me = await c.get_me()
        label = "Main" if i == 0 else "Helper"
        logger.info("Client %d (%s) started → @%s", i, label, me.username)
    except Exception as e:
        logger.error("Client %d failed to start: %s", i, e)


async def start_all_clients() -> None:
    if not clients:
        clients.extend(build_clients())  # in-loop construction — required by pyrotgfork >= 2.2
    logger.info("Starting %d Telegram client(s)...", len(clients))
    await asyncio.gather(*(start_one_client(i, c) for i, c in enumerate(clients)))


async def stop_one_client(c: Client) -> None:
    try:
        if c.is_connected:
            await c.stop()
    except Exception:  # noqa: S110
        pass


async def stop_all_clients() -> None:
    await asyncio.gather(*(stop_one_client(c) for c in clients))


# ── readiness / preflight (observability) ────────────────────────────
# The storage-channel probe is the ONLY heavy call here (one get_chat). It is TTL-cached so /readyz never
# triggers an MTProto call on the hot path (rate-limit risk); it is warmed once at startup by the lifespan.
_STORAGE_PROBE_TTL_SEC = 300.0
# status: "unknown" (never successfully probed) | "ok" | "error"; checked_at is a monotonic timestamp.
_storage_probe: dict[str, Any] = {"status": "unknown", "checked_at": 0.0}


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
        return str(_storage_probe["status"])
    if not getattr(tg_client, "is_connected", False):
        # Don't attempt get_chat on a disconnected client; keep whatever we last knew (often "unknown").
        return str(_storage_probe["status"])
    try:
        await tg_client.get_chat(settings.telegram_storage_channel_id)
        _storage_probe.update(status="ok", checked_at=now)
    except Exception:
        logger.warning("storage-channel preflight probe failed", exc_info=True)
        _storage_probe.update(status="error", checked_at=now)
    return str(_storage_probe["status"])


def telegram_status() -> dict[str, Any]:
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


async def start_telegram_client() -> None:
    """Called from app lifespan — starts the full pool."""
    await start_all_clients()


async def stop_telegram_client() -> None:
    """Called from app lifespan — stops the full pool."""
    await stop_all_clients()


# ── convenience helpers (always use tg_client) ───────────────────────


async def get_message_from_channel(message_id: int) -> Message:
    """Get a message from the storage channel by ID.

    Wrapped in a bounded retry + circuit breaker (Quick-win #3b): a transient RPC/network blip is retried a
    couple of times with short backoff instead of hard-failing the fetch; a FloodWait records a pool cooldown
    and propagates. Stays on ``tg_client`` (the main bot) — only it is guaranteed admin in the storage channel.
    """

    async def _call() -> Message:
        return cast(Message, await tg_client.get_messages(settings.telegram_storage_channel_id, message_id))

    return await resilient_call(
        _call,
        call_class="get_messages",
        breaker=messages_breaker,
        on_flood=lambda secs: mark_flood_wait(tg_client, secs),
    )


async def forward_to_storage_channel(from_chat_id: int, message_id: int) -> Message:
    """Copy a message into the storage channel by (chat_id, message_id) via MTProto.

    Called from the aiogram file-upload handler: aiogram receives the upload (Bot API, ≤20MB visibility) but the
    actual copy of the file (up to 2GB) goes through this pyrotgfork client. Works purely by IDs so no pyrogram
    ``Message`` object is required — an aiogram ``Message`` only needs to yield ``chat.id`` + ``message_id``.

    Bounded retry + circuit breaker (Quick-win #3b) smooths transient copy failures; a FloodWait records a pool
    cooldown and propagates. Stays on ``tg_client`` (the main bot) — the storage-channel admin.
    """

    async def _call() -> Message:
        return cast(
            Message,
            await tg_client.copy_message(
                chat_id=settings.telegram_storage_channel_id,
                from_chat_id=from_chat_id,
                message_id=message_id,
            ),
        )

    return await resilient_call(
        _call,
        call_class="forward",
        breaker=forward_breaker,
        on_flood=lambda secs: mark_flood_wait(tg_client, secs),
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
