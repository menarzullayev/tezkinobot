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
from typing import Any, TypeVar

from aiogram import Bot, Dispatcher
from aiogram.client.default import Default, DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.methods import TelegramMethod

from ..config import get_settings
from .fallback import router as fallback_router
from .filemanager import router as filemanager_router
from .funnel import router as funnel_router
from .markup import md_to_html
from .middleware import LocaleMiddleware
from .payments import router as payments_router
from .admincmd import router as admincmd_router
from .usersettings import router as usersettings_router

settings = get_settings()
logger = logging.getLogger("tezkino.tgbot")

_T = TypeVar("_T")


def _wants_html_markup(parse_mode: Any) -> bool:
    """True when an outgoing method should have its text run through :func:`md_to_html`.

    Convert only when the caller left ``parse_mode`` at the bot's default (the ``Default`` sentinel, which
    resolves to HTML here) or asked for HTML explicitly. If a handler ever opts into a *different* mode or
    ``None``, its text is passed through untouched.
    """
    return isinstance(parse_mode, Default) or parse_mode == ParseMode.HTML


class _HtmlMarkupBot(Bot):
    """A ``Bot`` that rewrites the legacy ``**bold**`` / ``__italic__`` / ``\\`code\\``` markup to HTML.

    Every ``message.answer`` / ``edit_text`` / ``callback.message.answer`` in the handlers ultimately
    dispatches a ``SendMessage`` / ``EditMessageText`` (etc.) through ``Bot.__call__``. Intercepting that
    single point lets the handlers keep authoring Markdown-ish text unchanged while the wire payload is
    valid HTML — no per-call-site edits, and interpolated names/ids are HTML-escaped centrally (see
    :func:`md_to_html`). Only the ``text`` / ``caption`` fields are touched, and only when the method is
    using the bot's default (HTML) parse mode.
    """

    async def __call__(self, method: TelegramMethod[_T], request_timeout: int | None = None) -> _T:
        updates: dict[str, str] = {}
        parse_mode = getattr(method, "parse_mode", None)
        if _wants_html_markup(parse_mode):
            for field in ("text", "caption"):
                value = getattr(method, field, None)
                if isinstance(value, str):
                    converted = md_to_html(value)
                    if converted != value:
                        updates[field] = converted
        if updates:
            method = method.model_copy(update=updates)
        return await super().__call__(method, request_timeout=request_timeout)


def build_bot() -> Bot | None:
    """Construct the aiogram Bot, or None when no bot token is configured.

    HTML parse mode + :class:`_HtmlMarkupBot` render the handlers' ``**bold**`` / ``__italic__`` /
    ``\\`code\\``` markup safely. Legacy ``Markdown`` mode was replaced because command names like
    ``/logout_all`` contain a literal ``_`` that legacy Markdown treats as an unclosed italic and rejects.
    """
    token = settings.telegram_bot_token
    if not token:
        logger.warning("No telegram_bot_token — aiogram command bot disabled (funnel/File Manager offline).")
        return None
    return _HtmlMarkupBot(token=token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))


def build_dispatcher() -> Dispatcher:
    """Construct the Dispatcher with in-memory FSM storage and the funnel + File Manager + settings routers."""
    dp = Dispatcher(storage=MemoryStorage())
    # Locale middleware (ADR-019): resolve the acting user's UI language into the i18n contextvar BEFORE any
    # handler or router-level middleware runs, so every t("key") renders in the user's language (default uz) with
    # no call-site change. Registered outer on each observer that carries a from_user (successful_payment is a
    # Message). One shared instance — it holds no per-update state.
    locale_mw = LocaleMiddleware()
    dp.message.outer_middleware(locale_mw)
    dp.callback_query.outer_middleware(locale_mw)
    dp.pre_checkout_query.outer_middleware(locale_mw)
    # Funnel first: /start (login-code + promo deep-link) must win before generic handlers.
    dp.include_router(funnel_router)
    # User settings (/language) — a distinct command surface; order among the real routers is not load-bearing.
    dp.include_router(usersettings_router)
    # Admin commands (/getme — bot self-introspection), gated on BOT_ADMIN_IDS (fail-closed).
    dp.include_router(admincmd_router)
    dp.include_router(filemanager_router)
    # Stars payments (ADR-018 step 4): pre_checkout_query + successful_payment handlers. Dormant until go-live
    # (no live invoice is sent without a purchase trigger); its update types (pre_checkout / successful_payment
    # message) don't overlap the funnel/File-Manager surface, so those routers are unaffected.
    dp.include_router(payments_router)
    # Fallback LAST: dismiss any callback no live handler matched (stale/renamed inline keyboard) so the
    # client spinner never hangs. Must be included after the real routers — it matches every callback.
    dp.include_router(fallback_router)
    return dp
