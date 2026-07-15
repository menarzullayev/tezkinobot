"""aiogram command layer — the sole Telegram update consumer (Bot API).

The bot is a **hybrid** (docs/superpowers/specs/2026-07-18-aiogram-hybrid-bot-design.md):

- **aiogram** (this package) owns ALL updates — funnel commands + File Manager commands/callbacks + file
  uploads. It is the single ``getUpdates`` consumer (a bot token allows exactly one).
- **pyrotgfork** (``app/telegram.py``) runs with ``no_updates=True`` — a called MTProto library only: 2GB file
  forward/delete to the storage channel, streaming/download, entitlement ``get_chat_member``.

``build_bot`` returns ``None`` when the bot token is absent, so the app boots without Telegram credentials
(tickets/admin/seed still work) — mirroring the ``_DisconnectedClient`` placeholder on the pyrotgfork side.
"""

import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from ..config import get_settings
from .filemanager import router as filemanager_router
from .funnel import router as funnel_router

settings = get_settings()
logger = logging.getLogger("tezkino.tgbot")


def build_bot() -> Bot | None:
    """Construct the aiogram Bot, or None when no bot token is configured.

    Markdown (legacy) parse mode matches the ``**bold**`` / ``\\`code\\``` markup the migrated handlers use.
    """
    token = settings.telegram_bot_token
    if not token:
        logger.warning("No telegram_bot_token — aiogram command bot disabled (funnel/File Manager offline).")
        return None
    return Bot(token=token, default=DefaultBotProperties(parse_mode=ParseMode.MARKDOWN))


def build_dispatcher() -> Dispatcher:
    """Construct the Dispatcher with in-memory FSM storage and the funnel + File Manager routers."""
    dp = Dispatcher(storage=MemoryStorage())
    # Funnel first: /start (login-code + promo deep-link) must win before generic handlers.
    dp.include_router(funnel_router)
    dp.include_router(filemanager_router)
    return dp
