"""Quick-win #3a: FloodWait-aware pool cooldown + streaming client selection.

Two things under test:
  1. The cooldown primitives (`mark_flood_wait` / `client_cooldown_remaining` / `available_clients`).
  2. `parallel_stream_generator` skips a cooled-down client when healthy peers exist, stays byte-for-byte
     identical on the happy path, and — on a single-client pool — backs off and retries a FloodWait rather
     than tight-looping or hanging.

Fake pyrogram clients (get_messages + stream_media) stand in for the pool; `asyncio.sleep` is stubbed in the
streaming module so the back-off path runs instantly.
"""

import asyncio
import types

from pyrogram.errors import FloodWait

import app.streaming as streaming
import app.telegram as telegram
from app.telegram import available_clients, client_cooldown_remaining, mark_flood_wait

CHUNK = 4
CHAT_ID = -1001234
MSG_ID = 55


# --------------------------------------------------------------------------- fakes


def _fake_msg():
    return types.SimpleNamespace(document=object(), video=None, audio=None)


class _FakeClient:
    """Records get_messages / stream_media calls. `flood_offsets` maps a chunk offset -> how many times to
    raise FloodWait before serving it (models a rate-limited client)."""

    def __init__(self, index, *, flood_offsets=None):
        self.pool_index = index
        self.flood_until = 0.0
        self.get_messages_calls = 0
        self.stream_offsets: list[int] = []
        self._flood = dict(flood_offsets or {})

    async def get_messages(self, chat_id, message_id):
        self.get_messages_calls += 1
        return _fake_msg()

    async def stream_media(self, msg, limit=1, offset=0):
        self.stream_offsets.append(offset)
        if self._flood.get(offset, 0) > 0:
            self._flood[offset] -= 1
            raise FloodWait(value=0)  # 0s flood -> cooldown is just the buffer, kept short for the test
        yield bytes([offset % 256]) * CHUNK


def _initial_message():
    return types.SimpleNamespace(chat=types.SimpleNamespace(id=CHAT_ID), id=MSG_ID)


def _install_pool(monkeypatch, pool):
    # available_clients() reads telegram.clients; the generator's `list(clients)` fallback reads streaming.clients.
    monkeypatch.setattr(telegram, "clients", pool)
    monkeypatch.setattr(streaming, "clients", pool)


async def _collect(gen):
    return [chunk async for chunk in gen]


# --------------------------------------------------------------------------- cooldown primitives


def test_mark_flood_wait_and_availability(monkeypatch):
    c0 = types.SimpleNamespace(pool_index=0, flood_until=0.0)
    c1 = types.SimpleNamespace(pool_index=1, flood_until=0.0)
    monkeypatch.setattr(telegram, "clients", [c0, c1])

    assert available_clients() == [c0, c1]  # nothing cooling
    mark_flood_wait(c0, 10)
    assert client_cooldown_remaining(c0) > 0.0
    assert available_clients() == [c1]  # c0 skipped while cooling


def test_cooldown_extends_never_shortens():
    c = types.SimpleNamespace(pool_index=0, flood_until=0.0)
    mark_flood_wait(c, 30)
    long_deadline = c.flood_until
    mark_flood_wait(c, 1)  # a shorter flow must NOT pull the deadline in
    assert c.flood_until == long_deadline


def test_cooldown_expires():
    c = types.SimpleNamespace(pool_index=0, flood_until=0.0)
    mark_flood_wait(c, 10)
    c.flood_until = 0.0  # simulate the window elapsing
    assert client_cooldown_remaining(c) == 0.0


# --------------------------------------------------------------------------- streaming: happy path unchanged


def test_stream_happy_path_uses_all_clients_in_order(monkeypatch):
    c0, c1 = _FakeClient(0), _FakeClient(1)
    _install_pool(monkeypatch, [c0, c1])

    chunks = asyncio.run(_collect(streaming.parallel_stream_generator(_initial_message(), 0, 16, chunk_size=CHUNK)))
    assert chunks == [bytes([i]) * CHUNK for i in range(4)]  # 4 ordered chunks
    assert c0.get_messages_calls >= 1 and c1.get_messages_calls >= 1  # both clients used (unchanged distribution)


# --------------------------------------------------------------------------- streaming: skip cooled client


def test_stream_skips_cooled_down_client(monkeypatch):
    c0, c1 = _FakeClient(0), _FakeClient(1)
    mark_flood_wait(c0, 100)  # c0 is cooling before the stream starts
    _install_pool(monkeypatch, [c0, c1])

    chunks = asyncio.run(_collect(streaming.parallel_stream_generator(_initial_message(), 0, 16, chunk_size=CHUNK)))
    assert chunks == [bytes([i]) * CHUNK for i in range(4)]  # every chunk still delivered, in order
    assert c0.get_messages_calls == 0 and c0.stream_offsets == []  # cooled client never touched
    assert c1.get_messages_calls >= 1  # healthy peer served the whole stream


# --------------------------------------------------------------------------- streaming: single-client FloodWait


def test_stream_single_client_floodwait_backs_off_and_retries(monkeypatch):
    # One client that FloodWaits once on chunk offset 1, then serves it. Must NOT hang or tight-loop.
    c0 = _FakeClient(0, flood_offsets={1: 1})
    _install_pool(monkeypatch, [c0])

    async def _no_sleep(*_a, **_k):
        return None

    monkeypatch.setattr(streaming.asyncio, "sleep", _no_sleep)  # skip the real back-off wait

    chunks = asyncio.run(_collect(streaming.parallel_stream_generator(_initial_message(), 0, 16, chunk_size=CHUNK)))
    assert chunks == [bytes([i]) * CHUNK for i in range(4)]  # all chunks delivered despite the flood
    assert c0.stream_offsets.count(1) == 2  # chunk 1 was attempted twice (flood, then success)
    assert client_cooldown_remaining(c0) > 0.0  # the client was cooled by the FloodWait
