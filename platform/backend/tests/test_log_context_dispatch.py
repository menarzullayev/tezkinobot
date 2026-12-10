"""An error line from a failing handler carries update_id, user_id, chat_id and the handler name (through a real Dispatcher).

The context middlewares are the production ones (app/infrastructure/logging_aiogram.py); the log goes through the
production logging chain (configure_logging, JSON to a buffer). No Telegram call is made.
"""

import asyncio
import io
import json
import logging
from typing import Any

import pytest
from aiogram import Bot, Dispatcher
from aiogram.types import Message

from app.infrastructure.logging_aiogram import HandlerLogContext, UpdateLogContext
from app.infrastructure.logging_setup import configure_logging


def test_error_line_from_failing_handler_carries_the_update_context() -> None:
    root = logging.getLogger()
    saved = list(root.handlers)
    buffer = io.StringIO()
    try:
        configure_logging("INFO", stream=buffer)
        log = logging.getLogger("tezkino.test_log_context")

        dp = Dispatcher()
        dp.update.outer_middleware(UpdateLogContext())
        dp.message.middleware(HandlerLogContext())

        @dp.message()
        async def failing(message: Message) -> None:
            log.error("handler failed for the order")
            raise RuntimeError("planted failure")

        update: dict[str, Any] = {
            "update_id": 777,
            "message": {
                "message_id": 1,
                "date": 1700000000,
                "chat": {"id": 555, "type": "private"},
                "from": {"id": 444, "is_bot": False, "first_name": "T"},
                "text": "hello",
            },
        }
        with pytest.raises(RuntimeError, match="planted failure"):
            asyncio.run(dp.feed_raw_update(bot=Bot("42:TEST"), update=update))
    finally:
        root.handlers[:] = saved

    lines = [line for line in buffer.getvalue().splitlines() if "handler failed for the order" in line]
    assert lines, "the handler's error line must reach the log"
    record = json.loads(lines[0])
    assert record["update_id"] == 777
    assert record["user_id"] == 444
    assert record["chat_id"] == 555
    assert record["handler"].endswith("failing")
