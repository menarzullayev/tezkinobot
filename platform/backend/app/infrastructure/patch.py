import asyncio
import functools
from collections.abc import Callable
from typing import Any, TypedDict, cast

from pyrogram import errors
from pyrogram import types as pyro_types
from pyrogram.client import Client as PyroClient
from pyrogram.filters import Filter
from pyrogram.handlers.callback_query_handler import CallbackQueryHandler
from pyrogram.handlers.chosen_inline_result_handler import ChosenInlineResultHandler
from pyrogram.handlers.inline_query_handler import InlineQueryHandler
from pyrogram.handlers.message_handler import MessageHandler
from pyrogram.raw.core.tl_object import TLObject
from pyrogram.session.session import Session


class ListenerCanceled(Exception):
    pass


class _Listener(TypedDict):
    future: asyncio.Future[Any]
    filters: Filter | Callable[..., Any] | None


class PatchedClient(PyroClient):
    # Pool attributes set by telegram.build_clients(); annotation only, so no runtime default is added.
    pool_index: int
    flood_until: float

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.listeners: dict[str, _Listener] = {}
        super().__init__(*args, **kwargs)

    async def start(self) -> None:
        await super().start()

    async def stop(self, *args: Any) -> None:
        await super().stop()

    """Custom methods for conversation support from pyromod && pyropatch"""

    async def check_cbd(self, buttons: pyro_types.InlineKeyboardMarkup) -> bool:
        if not buttons:
            return False
        for button_row in buttons.inline_keyboard:
            for button in button_row:
                if button.callback_data:
                    return True
        return False

    async def wait_for_callback_query(
        self,
        chat_id: int | None = None,
        message_id: int | None = None,
        inline_message_id: str | None = None,
        timeout: int | None = None,
        filters: Filter | None = None,
    ) -> pyro_types.CallbackQuery:
        if chat_id:
            if not message_id:
                raise TypeError("message_id is required")
            msg = await self.get_messages(chat_id=chat_id, message_ids=message_id)
            if msg.empty:  # type: ignore[union-attr]  # get_messages is typed as a union; a single id yields one Message
                raise ValueError("message id is invalid")
            if not msg.from_user.is_self:  # type: ignore[union-attr]  # same union; from_user is set for a bot's own message
                raise ValueError("cannot use self message")
            # if not await self.check_cbd(msg.reply_markup):
            #     raise TypeError("message type invalid [no callback button]")
            key = f"{chat_id}:{message_id}"
        elif inline_message_id:
            key = inline_message_id
        else:
            raise TypeError("chat_id or inline_message_id is required")
        future: asyncio.Future[Any] = self.loop.create_future()
        future.add_done_callback(functools.partial(self.remove_listener, key))
        self.listeners.update({key: {"future": future, "filters": filters}})
        return await asyncio.wait_for(future, timeout)

    async def wait_for_message(
        self,
        chat_id: str | int,
        filters: Filter | None = None,
        timeout: int | None = None,
    ) -> pyro_types.Message:
        if not isinstance(chat_id, int):
            chat = await self.get_chat(chat_id)
            chat_id = chat.id
        future: asyncio.Future[Any] = self.loop.create_future()
        future.add_done_callback(functools.partial(self.remove_listener, str(chat_id)))
        self.listeners.update({str(chat_id): {"future": future, "filters": filters}})
        return await asyncio.wait_for(future, timeout)

    async def wait_for_inline_query(
        self,
        user_id: int,
        filters: Filter | None = None,
        timeout: int | None = None,
    ) -> Any:
        future: asyncio.Future[Any] = self.loop.create_future()
        future.add_done_callback(functools.partial(self.remove_listener, str(user_id)))
        self.listeners.update({str(user_id): {"future": future, "filters": filters}})
        return await asyncio.wait_for(future, timeout)

    async def wait_for_inline_result(
        self,
        user_id: int,
        filters: Filter | None = None,
        timeout: int | None = None,
    ) -> Any:
        future: asyncio.Future[Any] = self.loop.create_future()
        future.add_done_callback(functools.partial(self.remove_listener, str(user_id)))
        self.listeners.update({str(user_id): {"future": future, "filters": filters}})
        return await asyncio.wait_for(future, timeout)

    def remove_listener(self, key: str, future: asyncio.Future[Any] | None = None) -> None:
        if key in self.listeners and future == self.listeners[key]["future"]:
            self.listeners.pop(key)

    def cancel_listener(self, key: str) -> None:
        listener = self.listeners.get(key)
        if not listener or listener["future"].done():
            return
        listener["future"].set_exception(ListenerCanceled())
        self.remove_listener(key, listener["future"])

    async def invoke(
        self,
        query: TLObject[Any],
        retries: int = Session.MAX_RETRIES,
        timeout: float = Session.WAIT_TIMEOUT,
        sleep_threshold: float | None = None,
    ) -> Any:
        while True:
            try:
                res = await super().invoke(
                    query=query,
                    retries=retries,
                    timeout=timeout,
                    # Pyrogram treats None as "use the client default"; its stub only declares float.
                    sleep_threshold=cast(float, sleep_threshold),
                )
                return res
            except errors.FloodWait as e:
                await asyncio.sleep(e.value + 2)


async def resolve_listener(
    client: PatchedClient,
    update: pyro_types.CallbackQuery | pyro_types.Message | pyro_types.InlineQuery | pyro_types.ChosenInlineResult,
) -> None:
    if isinstance(update, pyro_types.CallbackQuery):
        if update.message:
            key = f"{update.message.chat.id}:{update.message.id}"
        elif update.inline_message_id:
            key = update.inline_message_id
        else:
            return
    elif isinstance(update, (pyro_types.ChosenInlineResult, pyro_types.InlineQuery)):
        key = str(update.from_user.id)
    else:
        key = str(update.chat.id)

    listener = client.listeners.get(key)

    if listener and not listener["future"].done():
        # Update.continue_propagation is untyped in pyrogram; it only raises ContinuePropagation.
        if callable(listener["filters"]) and not await listener["filters"](client, update):
            cast(Callable[[], None], update.continue_propagation)()
        listener["future"].set_result(update)
        # Update.stop_propagation is untyped in pyrogram; it only raises StopPropagation.
        cast(Callable[[], None], update.stop_propagation)()
    else:
        if listener and listener["future"].done():
            client.remove_listener(key, listener["future"])


class Client(PatchedClient):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)

    async def start(self, *args: Any, **kwargs: Any) -> None:
        self.add_handler(CallbackQueryHandler(resolve_listener), group=-1)
        self.add_handler(InlineQueryHandler(resolve_listener), group=-1)
        self.add_handler(ChosenInlineResultHandler(resolve_listener), group=-1)
        self.add_handler(MessageHandler(resolve_listener), group=-1)
        await super().start(*args, **kwargs)
