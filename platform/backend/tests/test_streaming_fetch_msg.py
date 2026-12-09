"""fetch_msg media check: a list or a DraftMessage returned for one message id counts as "no media".

With no client holding a usable message, `parallel_stream_generator` yields nothing instead of serving garbage
or hanging.
"""

import asyncio
import types
from collections.abc import AsyncIterator

import pytest
from pyrogram.enums import ChatType
from pyrogram.types import Chat, DraftMessage, Message

from app.infrastructure import streaming, telegram

CHAT_ID = -1001234
MSG_ID = 55


class _ReturningClient:
    """Fake pyrogram client whose get_messages returns a fixed value."""

    def __init__(self, index: int, result: object) -> None:
        self.pool_index = index
        self.flood_until = 0.0
        self._result = result

    async def get_messages(self, chat_id: int, message_id: int) -> object:
        return self._result

    async def stream_media(self, msg: object, limit: int = 1, offset: int = 0) -> AsyncIterator[bytes]:
        yield b"unreachable"


def _initial_message() -> Message:
    return Message(id=MSG_ID, chat=Chat(id=CHAT_ID, type=ChatType.CHANNEL))


async def _collect(gen: AsyncIterator[bytes]) -> list[bytes]:
    return [chunk async for chunk in gen]


@pytest.mark.parametrize(
    "result",
    [
        [types.SimpleNamespace(document=object(), video=None, audio=None)],
        object.__new__(DraftMessage),
    ],
    ids=["list", "draft"],
)
def test_list_or_draft_result_counts_as_no_media(monkeypatch: pytest.MonkeyPatch, result: object) -> None:
    client = _ReturningClient(0, result)
    monkeypatch.setattr(telegram, "clients", [client])
    monkeypatch.setattr(streaming, "clients", [client])

    chunks = asyncio.run(_collect(streaming.parallel_stream_generator(_initial_message(), 0, 16, chunk_size=4)))
    assert chunks == []  # no client holds media, so the stream ends empty instead of serving garbage
