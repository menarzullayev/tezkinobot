"""Healthchecks heartbeat for the app process (0007 ops).

At boot one /start ping; then every 60 s a ping while ready and /fail while not. Ready means: the platform database
answers (SELECT 1 with a short timeout) and the last good Telegram call (get_me, made in every cycle) is under five
minutes old. Without HC_PING_KEY nothing is sent, but the checks still run. The ping URL carries the key: it never
reaches a log, so errors are logged by exception type only.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

import httpx
from aiogram import Bot
from sqlalchemy import text

from app.infrastructure.database import async_session

logger = logging.getLogger("tezkino.heartbeat")

HC_BASE = "https://hc-ping.com"
INTERVAL_S = 60.0
TELEGRAM_FRESH_S = 300.0
DB_TIMEOUT_S = 3.0


async def telegram_answers(bot: Bot | None) -> bool:
    """get_me on the bot: True only for a real answer (a failed call is a normal return, so it is checked here)."""
    if bot is None:
        return False
    try:
        await asyncio.wait_for(bot.get_me(), DB_TIMEOUT_S * 3)
    except Exception as exc:
        logger.warning("heartbeat: telegram probe failed (%s)", type(exc).__name__)
        return False
    return True


async def database_answers() -> bool:
    try:
        async with async_session() as db:
            await asyncio.wait_for(db.execute(text("SELECT 1")), DB_TIMEOUT_S)
    except Exception as exc:
        logger.warning("heartbeat: database probe failed (%s)", type(exc).__name__)
        return False
    return True


class Beat:
    def __init__(self, key: str, slug: str, client: httpx.AsyncClient) -> None:
        self.key = key
        self.slug = slug
        self.client = client
        self.telegram_ok_at: float | None = None
        self.started = False

    def _url(self, suffix: str, query: str) -> str:
        return f"{HC_BASE}/{self.key}/{self.slug}{suffix}{query}"

    async def _send(self, suffix: str = "", query: str = "") -> None:
        if not self.key:
            return
        try:
            await self.client.get(self._url(suffix, query))
        except httpx.HTTPError as exc:
            logger.warning("heartbeat ping failed (%s)", type(exc).__name__)

    async def once(
        self,
        telegram_probe: Callable[[], Awaitable[bool]],
        db_probe: Callable[[], Awaitable[bool]] = database_answers,
    ) -> bool:
        """One cycle: refresh the Telegram time, check the database, send the matching ping. Returns readiness."""
        if await telegram_probe():
            self.telegram_ok_at = time.monotonic()
        fresh = self.telegram_ok_at is not None and time.monotonic() - self.telegram_ok_at < TELEGRAM_FRESH_S
        ready = fresh and await db_probe()
        if not self.started:
            self.started = True
            await self._send("/start", "?create=1")
            return ready
        if ready:
            await self._send()
        else:
            await self._send("/fail")
        return ready


async def run(beat: Beat, telegram_probe: Callable[[], Awaitable[bool]]) -> None:
    while True:
        try:
            await beat.once(telegram_probe)
        except Exception as exc:
            logger.warning("heartbeat cycle failed (%s)", type(exc).__name__)
        await asyncio.sleep(INTERVAL_S)
