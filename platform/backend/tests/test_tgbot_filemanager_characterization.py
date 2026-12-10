"""Characterization of app/presentation/bot/filemanager.py before it moves (0008.42, PR2a).

Pins the behaviour a user sees today: the pure helpers, the /myfiles command and the "my files" callback.
Expected values were taken from the current code (characterization, not a spec). A later PR that changes the
behaviour must change these tests on purpose.
"""

import asyncio
from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.types import InlineKeyboardButton
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.infrastructure.database import Base
from app.infrastructure.models import File, User
from app.modules.storage.presentation import filemanager as fm
from app.presentation.bot.i18n import t


def _sessionmaker() -> tuple[Any, Callable[[], AsyncSession]]:
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def _file(user_id: int, name: str, file_type: str, size: int, msg: int) -> File:
    return File(
        user_id=user_id,
        folder_id=None,
        file_id=f"fid-{name}",
        file_unique_id=f"uid-{name}",
        channel_message_id=msg,
        file_name=name,
        file_size=size,
        file_type=file_type,
    )


def _message(user_id: int) -> MagicMock:
    message = MagicMock()
    message.from_user.id = user_id
    message.answer = AsyncMock()
    return message


def _callback(user_id: int) -> MagicMock:
    callback = MagicMock()
    callback.from_user.id = user_id
    callback.message.answer = AsyncMock()
    callback.answer = AsyncMock()
    return callback


@pytest.fixture
def web_button(monkeypatch: pytest.MonkeyPatch) -> None:
    # The web-app button needs settings and a signed ticket; characterization only needs a stable button.
    monkeypatch.setattr(fm, "_web_button", AsyncMock(return_value=InlineKeyboardButton(text="web", callback_data="w")))


@pytest.fixture
def db(monkeypatch: pytest.MonkeyPatch) -> Any:
    engine, session_factory = _sessionmaker()
    monkeypatch.setattr(fm, "async_session", session_factory)

    async def _create() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return session_factory


def _seed(session_factory: Callable[[], AsyncSession], files: list[File]) -> None:
    async def _go() -> None:
        async with session_factory() as s:
            s.add(User(id=1, telegram_id=100, username="u"))
            s.add_all(files)
            await s.commit()

    asyncio.run(_go())


# ─────────────────────────── pure helpers ───────────────────────────


@pytest.mark.parametrize(
    ("file_type", "expected"),
    [("video", "Video"), ("audio", "Audio"), ("document", "Hujjat"), ("image", "Rasm"), ("sticker", "sticker")],
)
def test_type_label_maps_known_types_and_passes_unknown_through(file_type: str, expected: str) -> None:
    assert fm._type_label(file_type) == expected


@pytest.mark.parametrize(
    ("data", "index", "expected"),
    [
        ("file:42", 1, 42),
        ("folder:7:extra", 1, 7),
        ("cmd:1:2", 2, 2),
        ("folder:abc", 1, None),  # stale keyboard: non-numeric id
        ("folder:", 1, None),  # stale keyboard: empty id
        ("folder", 1, None),  # stale keyboard: no id segment
        ("folder:²", 1, None),  # unicode superscript digit: .isdecimal() rejects it, int() would not
        ("cmd:1", 2, None),  # index beyond the segments
    ],
)
def test_cb_int_parses_or_rejects_the_id_segment(data: str, index: int, expected: int | None) -> None:
    assert fm._cb_int(data, index) == expected


# ─────────────────────────── /myfiles ───────────────────────────


def test_myfiles_empty_answers_empty_text(db: Any, web_button: None) -> None:
    _seed(db, [])
    message = _message(100)
    asyncio.run(fm.myfiles_command(message))
    message.answer.assert_awaited_once()
    args, kwargs = message.answer.call_args
    assert args == (t("files.empty"),)
    assert "reply_markup" not in kwargs


def test_myfiles_lists_newest_ten_with_icons_sizes_and_web_button(db: Any, web_button: None) -> None:
    _seed(
        db, [_file(1, f"clip{i}.mp4", "video", 2048, i) for i in range(12)] + [_file(1, "doc.pdf", "document", 10, 99)]
    )
    message = _message(100)
    asyncio.run(fm.myfiles_command(message))

    message.answer.assert_awaited_once()
    text = message.answer.call_args.args[0]
    assert text.startswith(t("files.header"))
    assert text.endswith(t("files.manage_hint"))
    # 13 files exist; the query takes the 10 newest, so exactly 10 rows are rendered (one "└" marker each)
    assert text.count("└") == 10
    # every row renders its size through format_size: 2048 bytes -> "2.0 KB"; the 10-byte doc -> "10.0 B"
    assert text.count("└ 2.0 KB") + text.count("└ 10.0 B") == 10
    markup = message.answer.call_args.kwargs["reply_markup"]
    labels = [[btn.text for btn in row] for row in markup.inline_keyboard]
    assert labels[0] == [t("btn.my_folders")]
    assert labels[1] == ["web"]


# ─────────────────────────── "my files" callback ───────────────────────────


def test_show_files_callback_empty_answers_and_acknowledges(db: Any, web_button: None) -> None:
    _seed(db, [])
    callback = _callback(100)
    asyncio.run(fm.cb_show_files(callback))
    callback.message.answer.assert_awaited_once()
    assert callback.message.answer.call_args.args == (t("files.empty"),)
    callback.answer.assert_awaited_once_with()


def test_show_files_callback_lists_files_and_acknowledges(db: Any, web_button: None) -> None:
    _seed(db, [_file(1, "a.mp3", "audio", 5, 1), _file(1, "b.png", "image", 5, 2)])
    callback = _callback(100)
    asyncio.run(fm.cb_show_files(callback))
    callback.message.answer.assert_awaited_once()
    text = callback.message.answer.call_args.args[0]
    assert text.startswith(t("files.header"))
    assert "🎵" in text and "🖼" in text
    callback.answer.assert_awaited_once_with()


def test_show_files_callback_unknown_user_sees_empty_list(db: Any, web_button: None) -> None:
    _seed(db, [_file(1, "a.mp3", "audio", 5, 1)])
    callback = _callback(999)  # no User row for this telegram id
    asyncio.run(fm.cb_show_files(callback))
    assert callback.message.answer.call_args.args == (t("files.empty"),)
