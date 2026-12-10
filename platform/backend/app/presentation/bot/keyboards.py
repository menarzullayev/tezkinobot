"""Shared inline-keyboard helpers for the aiogram command bot.

Currently: the "open the web / Mini-App" entry button, shared by the funnel and File Manager routers so
the HTTPS-vs-plain-URL decision lives in exactly one place.
"""

from aiogram.types import InlineKeyboardButton, WebAppInfo

from app.modules.identity_auth.infrastructure.web_login import build_web_auth_url


async def web_entry_button(telegram_id: int, text: str = "🌐 Web'da ochish") -> InlineKeyboardButton:
    """An authenticated web/Mini-App entry button, HTTPS-safe.

    Telegram only accepts ``WebAppInfo`` URLs served over HTTPS (an ``http://`` URL is rejected with
    ``Web App URL ... is invalid: Only HTTPS links are allowed``). In production ``WEB_BASE_URL`` is
    ``https://…`` so we return a real Mini-App (``web_app``) button; in local/dev it is
    ``http://localhost:5173`` so we fall back to a plain URL button, which opens the same authenticated
    link in a browser. Prod behaviour is therefore unchanged; dev no longer crashes on send.
    """
    url = await build_web_auth_url(telegram_id)
    if url.startswith("https://"):
        return InlineKeyboardButton(text=text, web_app=WebAppInfo(url=url))
    return InlineKeyboardButton(text=text, url=url)
