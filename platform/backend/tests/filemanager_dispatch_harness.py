"""Shared harness for the file manager characterization through a real aiogram Dispatcher (0007 storage).

Every update enters through ``Dispatcher.feed_raw_update``, so router filters (private chat, commands, callback
prefixes) and FSM state filters run as in production. Bot API calls go to ``FakeSession``, which records
``(method, params)`` and answers with the minimum the method's return type needs. Storage is in-memory SQLite; the
storage channel (MTProto) is replaced by recorders. Expected values in the test modules are the current behaviour,
not a spec: a later change of behaviour must change them on purpose.
"""

import asyncio
import itertools
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, TypeVar

import pytest
from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.fsm.storage.base import StorageKey
from aiogram.methods import TelegramMethod
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.modules.identity_auth.infrastructure import users as identity_users
from app.infrastructure.database import Base
from app.infrastructure.models import File, Folder, User
from app.modules.storage.presentation import filemanager as fm

OWNER_TG = 100
OTHER_TG = 200

_ids = itertools.count(1)
# Telegram marks an inaccessible message with date 0; aiogram parses such a callback message as InaccessibleMessage.
_NOW = 1_700_000_000
_T = TypeVar("_T")


class FakeCoreSession:
    async def __aenter__(self) -> FakeCoreSession:
        return self

    async def __aexit__(self, *exc: object) -> bool:
        return False

    async def commit(self) -> None:
        return None


async def _fake_upsert_core_user(core_db: object, telegram_id: int, **kwargs: object) -> None:
    return None


class FakeSession(BaseSession):
    """Records every Bot API call; bool methods answer True, message methods answer a Message."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def make_request(self, bot: Bot, method: TelegramMethod[Any], *args: Any, **kwargs: Any) -> Any:
        params = method.model_dump(exclude_none=True)
        self.calls.append((method.__api_method__, params))
        if method.__returning__ is bool:
            return True
        chat_id = params.get("chat_id", OWNER_TG)
        data = {
            "message_id": 900 + len(self.calls),
            "date": _NOW,
            "chat": {"id": chat_id, "type": "private"},
            "text": params.get("text", ""),
        }
        # Bound to the bot, so that message.edit_text() in a handler reaches this session again.
        return Message.model_validate(data, context={"bot": bot})

    def stream_content(
        self,
        url: str,
        headers: dict[str, Any] | None = None,
        timeout: int = 0,
        chunk_size: int = 0,
        raise_for_status: bool = True,
    ) -> AsyncGenerator[bytes]:
        # Abstract in BaseSession; the file manager never downloads, so this is never reached.
        raise NotImplementedError

    async def close(self) -> None:
        return None


@dataclass
class Env:
    dp: Dispatcher
    bot: Bot
    session: FakeSession
    factory: Callable[[], AsyncSession]
    engine: AsyncEngine
    loop: asyncio.AbstractEventLoop
    forwards: list[tuple[int, int]] = field(default_factory=list)
    deletes: list[Any] = field(default_factory=list)
    forward_error: Exception | None = None

    def run(self, coro: Awaitable[_T]) -> _T:
        # One loop per test: the aiosqlite connection of the StaticPool stays bound to the loop that opened it.
        return self.loop.run_until_complete(coro)

    def send(self, update: dict[str, Any]) -> None:
        self.run(self.dp.feed_raw_update(bot=self.bot, update=update))

    def close(self) -> None:
        # Detach the module-level router again, so the production build_dispatcher() can attach it later.
        fm.router._parent_router = None
        self.run(self.engine.dispose())
        self.loop.close()

    def calls(self, method: str) -> list[dict[str, Any]]:
        return [params for name, params in self.session.calls if name == method]

    def last_text(self) -> str:
        return str(self.session.calls[-1][1]["text"])

    def state(self, uid: int) -> str | None:
        key = StorageKey(bot_id=self.bot.id, chat_id=uid, user_id=uid)
        return self.run(self.dp.storage.get_state(key))

    def db(self, fn: Callable[[AsyncSession], Awaitable[_T]]) -> _T:
        async def _go() -> _T:
            async with self.factory() as session:
                return await fn(session)

        return self.run(_go())


def make_env(monkeypatch: pytest.MonkeyPatch) -> Env:
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _create() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_create())
    monkeypatch.setattr(fm, "async_session", factory)
    monkeypatch.setattr(identity_users, "async_session", factory)
    monkeypatch.setattr(identity_users, "core_async_session", lambda: FakeCoreSession())
    monkeypatch.setattr(identity_users, "upsert_core_user", _fake_upsert_core_user)

    # The router is module-level: detach it from the Dispatcher of the previous test before including it again.
    fm.router._parent_router = None
    dp = Dispatcher()
    dp.include_router(fm.router)
    session = FakeSession()
    env = Env(dp=dp, bot=Bot("42:TEST", session=session), session=session, factory=factory, engine=engine, loop=loop)

    async def _forward(from_chat_id: int, message_id: int) -> SimpleNamespace:
        env.forwards.append((from_chat_id, message_id))
        if env.forward_error is not None:
            raise env.forward_error
        return SimpleNamespace(id=555)

    async def _delete(message_ids: Any) -> bool:
        env.deletes.append(message_ids)
        return True

    monkeypatch.setattr(fm, "forward_to_storage_channel", _forward)
    monkeypatch.setattr(fm, "delete_from_storage_channel", _delete)
    return env


def seed(env: Env, *, folders: list[Folder] | None = None, files: list[File] | None = None, users: bool = True) -> None:
    async def _go(s: AsyncSession) -> None:
        if users:
            s.add_all([User(id=1, telegram_id=OWNER_TG, username="owner"), User(id=2, telegram_id=OTHER_TG)])
        s.add_all(folders or [])
        s.add_all(files or [])
        await s.commit()

    env.db(_go)


def base_folders() -> list[Folder]:
    return [Folder(id=1, user_id=1, name="Kino"), Folder(id=2, user_id=1, name="Musiqa")]


def make_file(
    fid: int,
    *,
    user_id: int = 1,
    folder_id: int | None = None,
    name: str = "film.mp4",
    file_type: str = "video",
    size: int = 2048,
    public_hash: str | None = None,
) -> File:
    return File(
        id=fid,
        user_id=user_id,
        folder_id=folder_id,
        file_id=f"tg-{fid}",
        file_unique_id=f"u-{fid}",
        channel_message_id=7000 + fid,
        file_name=name,
        file_size=size,
        file_type=file_type,
        public_hash=public_hash,
    )


def _user(uid: int) -> dict[str, Any]:
    return {"id": uid, "is_bot": False, "first_name": "T"}


def _chat(uid: int) -> dict[str, Any]:
    return {"id": uid, "type": "private"}


def text(uid: int, body: str) -> dict[str, Any]:
    message: dict[str, Any] = {
        "message_id": next(_ids),
        "date": _NOW,
        "chat": _chat(uid),
        "from": _user(uid),
        "text": body,
    }
    if body.startswith("/"):
        message["entities"] = [{"type": "bot_command", "offset": 0, "length": len(body.split()[0])}]
    return {"update_id": next(_ids), "message": message}


def callback(uid: int, data: str) -> dict[str, Any]:
    return {
        "update_id": next(_ids),
        "callback_query": {
            "id": str(next(_ids)),
            "chat_instance": "ci",
            "from": _user(uid),
            "data": data,
            "message": {"message_id": 5, "date": _NOW, "chat": _chat(uid), "from": _user(uid), "text": "menu"},
        },
    }


def media(uid: int, field_name: str, payload: Any) -> dict[str, Any]:
    return {
        "update_id": next(_ids),
        "message": {
            "message_id": next(_ids),
            "date": _NOW,
            "chat": _chat(uid),
            "from": _user(uid),
            field_name: payload,
        },
    }


def buttons(params: dict[str, Any]) -> list[tuple[str, str | None]]:
    markup = params.get("reply_markup", {})
    return [(b["text"], b.get("callback_data")) for row in markup.get("inline_keyboard", []) for b in row]
