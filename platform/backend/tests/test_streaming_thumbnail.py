"""A photo-only message's thumbnail is the photo's own file_id (pyrogram Photo), not an indexed value."""

import asyncio
from io import BytesIO
from types import SimpleNamespace
from typing import Any

import pytest
from pyrogram.types import Photo, Thumbnail

from app.routers import streaming as sr


class _Tg:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def download_media(self, file_id: str, in_memory: bool = True) -> BytesIO:
        self.calls.append(file_id)
        return BytesIO(b"jpg")


class _Db:
    def __init__(self, row: Any) -> None:
        self._row = row

    async def execute(self, _query: Any) -> Any:
        return SimpleNamespace(scalar_one_or_none=lambda: self._row)


def test_photo_only_message_thumbnail_uses_photo_file_id(monkeypatch: pytest.MonkeyPatch) -> None:
    photo = Photo(sizes=[Thumbnail(file_id="PHOTO-FID", file_unique_id="U", width=1, height=1, file_size=1)], date=None)
    message = SimpleNamespace(video=None, document=None, audio=None, photo=photo)
    row = SimpleNamespace(channel_message_id=7, thumbnail_file_id="STORED-THUMB")
    tg = _Tg()

    async def _get_message(_channel_message_id: int) -> Any:
        return message

    monkeypatch.setattr(sr, "get_message_from_channel", _get_message)
    monkeypatch.setattr(sr, "tg_client", tg)

    response = asyncio.run(sr.get_thumbnail(file_id=1, db=_Db(row), current_user=SimpleNamespace(id=1)))
    assert response.status_code == 200
    assert tg.calls == ["PHOTO-FID"]
