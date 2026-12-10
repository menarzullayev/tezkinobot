"""aiogram locale middleware — resolve each update's UI locale into the i18n contextvar (ADR-019).

Registered as an OUTER middleware on the Dispatcher's message / callback_query / pre_checkout_query observers, so
it runs *before* the router-level middlewares (the funnel's auth allow-list) and every ``t("key")`` a handler
calls renders in the user's chosen language WITHOUT any call-site change.

Resolution: read ``User.language`` for the update's ``from_user`` (default ``uz`` when the row/language is unset
or the user is anonymous), validate it against ``SUPPORTED_LOCALES``, set the :data:`current_locale` contextvar for
the handler, and reset it afterwards. Default is always uz (first contact) — no auto ``language_code`` detection.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from app.presentation.bot.locale import resolve_user_locale
from .i18n import DEFAULT_LOCALE, reset_locale, set_locale


class LocaleMiddleware(BaseMiddleware):
    """Set the i18n locale contextvar from the acting user's persisted language for the duration of one update."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        # Works for Message / CallbackQuery / PreCheckoutQuery — each carries `from_user`. Anonymous → uz.
        user = getattr(event, "from_user", None)
        locale = await resolve_user_locale(user.id) if user is not None else DEFAULT_LOCALE
        token = set_locale(locale)
        try:
            return await handler(event, data)
        finally:
            reset_locale(token)
