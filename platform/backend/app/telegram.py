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
