"""
Custom streaming utilities for Telegram media files.
Multi-client parallel streaming for maximum download speed.
"""

import asyncio
import logging
from collections.abc import AsyncGenerator, AsyncIterator
from typing import cast

logger = logging.getLogger(__name__)


from pyrogram.client import Client
from pyrogram.types import DraftMessage, Message

from app.config import get_settings
from .telegram import available_clients, client_cooldown_remaining, clients, mark_flood_wait
from .tg_resilience import flood_wait_seconds

settings = get_settings()

logger = logging.getLogger("streamer")
logger.setLevel(logging.INFO)


# Global semaphores to limit concurrency per client across all streams
_client_semaphores: dict[int, asyncio.Semaphore] = {}

# FloodWait handling on the streaming hot path (Quick-win #3a).
_STREAM_MAX_FLOOD_RETRIES = 2  # per-chunk FloodWait requeues before the chunk is failed
_STREAM_COOLDOWN_CAP_SEC = 30.0  # cap a single back-off sleep when EVERY client is cooling down


def get_client_semaphore(client_index: int) -> asyncio.Semaphore:
    if client_index not in _client_semaphores:
        # Use the configured concurrency limit
        _client_semaphores[client_index] = asyncio.Semaphore(settings.telegram_client_concurrency)
    return _client_semaphores[client_index]


async def parallel_stream_generator(
    initial_message: Message,
    offset: int,
    length: int,
    chunk_size: int = 1024 * 1024,
    concurrency: int | None = None,
) -> AsyncGenerator[bytes]:
    """
    Fetch file chunks in parallel using the client pool.
    Each worker uses its own client and fetches its own Message object
    to avoid cross-bot FILE_REFERENCE_INVALID errors.
    """
    # FloodWait-aware selection (Quick-win #3a): prefer clients NOT in cooldown so a rate-limited client
    # (e.g. hit during a big stream) is skipped while healthy peers keep serving. Fall back to the full pool
    # only when EVERY client is cooling (single-client deploys still progress, paced by the per-chunk back-off
    # below). Happy path: nothing is cooling → ``usable`` equals ``clients`` in the same order, so the fetch and
    # worker→client binding are byte-for-byte identical to before.
    usable = available_clients() or list(clients)
    usable_size = len(usable)
    if concurrency is None:
        concurrency = max(usable_size, 1)

    start_chunk = offset // chunk_size
    end_chunk = (offset + length - 1) // chunk_size
    total_chunks = end_chunk - start_chunk + 1

    chat_id = initial_message.chat.id
    message_id = initial_message.id

    # ── Pre-fetch messages for ALL usable clients in parallel (eliminates lag) ──
    async def fetch_msg(client: Client, idx: int) -> tuple[int, Message | None]:
        try:
            # A single message id returns one Message (the stub also allows lists, which this id never yields).
            # One id yields one message; a list or a draft has no media attributes and counts as no media.
            msg = await client.get_messages(chat_id, message_id)
            if msg and not isinstance(msg, list | DraftMessage) and (msg.document or msg.video or msg.audio):
                return (idx, msg)
            else:
                logger.warning("Bot %d: message %d has no media", idx, message_id)
                return (idx, None)
        except Exception as e:
            logger.error("Bot %d: failed to fetch message: %s", idx, e)
            return (idx, None)

    # Fetch all in parallel — fast!
    fetch_tasks = []
    for i in range(concurrency):
        c = usable[i % usable_size]
        c_idx = getattr(c, "pool_index", i % usable_size)
        fetch_tasks.append(fetch_msg(c, c_idx))

    fetch_results = await asyncio.gather(*fetch_tasks)
    client_messages = {idx: msg for idx, msg in fetch_results if msg is not None}

    if not client_messages:
        logger.error("No client could fetch the message")
        return

    # Task queue
    task_queue: asyncio.Queue[int] = asyncio.Queue()
    for i in range(total_chunks):
        task_queue.put_nowait(start_chunk + i)

    # Pre-create Futures for ordered yielding
    loop = asyncio.get_running_loop()
    results = {(start_chunk + i): loop.create_future() for i in range(total_chunks)}

    def _pick_client(default_client: Client) -> tuple[Client, int | None, Message | None]:
        """Pick a (client, pool_index, msg) to serve the next chunk, skipping FloodWait-cooled clients.

        Prefers the worker's own client, then any other usable client we hold a message handle for. If every
        candidate is cooling, returns the default anyway so the worker can back off (rather than loop tight)."""
        for c in (default_client, *usable):
            c_idx = getattr(c, "pool_index", None)
            if client_cooldown_remaining(c) <= 0.0 and c_idx is not None and client_messages.get(c_idx) is not None:
                return c, c_idx, client_messages[c_idx]
        d_idx = getattr(default_client, "pool_index", None)
        return default_client, d_idx, (client_messages.get(d_idx) if d_idx is not None else None)

    async def _serve_chunk(default_client: Client, chunk_idx: int) -> None:
        """Resolve EXACTLY ONE chunk's future before returning — no requeue, so a chunk is never orphaned
        (which would deadlock the ordered yield below). Migrates off cooled-down clients and retries a bounded
        number of FloodWaits; on exhaustion it fails the chunk (bounded failure, never a hang)."""
        for attempt in range(_STREAM_MAX_FLOOD_RETRIES + 1):
            client, c_idx, msg = _pick_client(default_client)
            if c_idx is None or msg is None:
                if not results[chunk_idx].done():
                    results[chunk_idx].set_exception(RuntimeError("no client could access the file"))
                return

            remaining = client_cooldown_remaining(client)
            if remaining > 0.0:
                # Every serving client is cooling — back off (bounded) instead of hammering, then re-pick a
                # (hopefully recovered) client. Prevents a tight FloodWait loop on single-client pools.
                await asyncio.sleep(min(remaining, _STREAM_COOLDOWN_CAP_SEC))
                client, c_idx, msg = _pick_client(default_client)
                if c_idx is None or msg is None:
                    if not results[chunk_idx].done():
                        results[chunk_idx].set_exception(RuntimeError("no client could access the file"))
                    return

            try:
                # Semaphore keeps us under the client's max_concurrent_transmissions (avoids "Request refused").
                semaphore = get_client_semaphore(c_idx)
                async with semaphore:
                    data = b""
                    # stream_media returns an async iterator for a single-chunk read; the stub's union is wider.
                    parts = cast(AsyncIterator[bytes], client.stream_media(msg, limit=1, offset=chunk_idx))
                    async for part in parts:
                        data += part
                if not results[chunk_idx].done():
                    results[chunk_idx].set_result(data)
                return
            except Exception as e:
                secs = flood_wait_seconds(e)
                if secs is not None and attempt < _STREAM_MAX_FLOOD_RETRIES:
                    # Cool this client so the next _pick_client migrates to a healthy peer, then retry.
                    mark_flood_wait(client, secs)
                    continue
                logger.error("Bot %s failed chunk %d: %s", c_idx, chunk_idx, e)
                if not results[chunk_idx].done():
                    results[chunk_idx].set_exception(e)
                return

    async def worker(worker_id: int) -> None:
        default_client = usable[worker_id % usable_size]

        while not task_queue.empty():
            try:
                chunk_idx = task_queue.get_nowait()
            except asyncio.QueueEmpty:
                break
            try:
                await _serve_chunk(default_client, chunk_idx)
            finally:
                task_queue.task_done()

    # Launch workers
    worker_tasks = [asyncio.create_task(worker(i)) for i in range(concurrency)]

    # Yield results in order
    current_idx = start_chunk
    try:
        for _ in range(total_chunks):
            chunk_data = await results[current_idx]
            yield chunk_data
            del results[current_idx]
            current_idx += 1
    finally:
        for w in worker_tasks:
            w.cancel()


async def stream_file(
    client: object,  # kept for API compat; pool is used instead
    message: Message,
    from_bytes: int,
    until_bytes: int,
) -> AsyncGenerator[bytes]:
    """Stream a file range using the multi-client pool."""
    CHUNK_SIZE = 1024 * 1024

    total_bytes_needed = until_bytes - from_bytes + 1
    bytes_yielded = 0
    bytes_to_skip = from_bytes % CHUNK_SIZE

    logger.debug("Streaming %d-%d (%d bytes)", from_bytes, until_bytes, total_bytes_needed)

    async for chunk in parallel_stream_generator(message, from_bytes, total_bytes_needed):
        if bytes_to_skip > 0:
            chunk = chunk[bytes_to_skip:]
            bytes_to_skip = 0

        remaining = total_bytes_needed - bytes_yielded
        if len(chunk) > remaining:
            chunk = chunk[:remaining]

        yield chunk
        bytes_yielded += len(chunk)
        if bytes_yielded >= total_bytes_needed:
            break
