"""Plain text in the bot: a promo code, or a search (ADR-023 #9/#15/#16).

Two funnel leaks close here.

**The screenshot path.** A reel prints a tappable `t.me/<bot>?start=CODE` link AND the bare code, because
reels get screenshotted and re-shared and the link does not survive that. Until now the bare code went
nowhere: no router matched plain text, so the viewer typed `X701`, got NO reply at all, and left. The deep
link and `/promo` worked; the path most reel viewers actually take did not.

**Search.** Every competitor answers plain text with a search — @FilmoroMedia literally says "write the film
name, I'll find it". Making the viewer press a button first is a step nobody else charges.

Disambiguation is by SHAPE, and the order matters: a promo code is short and alphanumeric, so a code-shaped
string is tried as a code first and falls through to search when it is not one. A film genuinely named like a
code still finds itself that way; the reverse (treating a real code as a search) would strand the reel
visitor, which is the expensive direction.

Registered on its own router included AFTER the File Manager, and filtered on ``StateFilter(None)``, so an
FSM step mid-flow (rename a file, name a folder) is never swallowed by this catch-all.
"""

from __future__ import annotations

import logging
import re

from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from .. import analytics
from ..bot_common import get_or_create_user
from ..database import async_session
from ..config import get_settings
from ..core_store import core_async_session
from .i18n import SUPPORTED_LOCALES, reset_locale, set_locale, t

logger = logging.getLogger("tezkino.tgbot.discovery")
router = Router(name="discovery")
settings = get_settings()

# Promo codes are normalised to trimmed UPPERCASE alphanumerics (`promo._normalize_code`). The bound is
# deliberately tight: a long alphanumeric string is far more likely to be a film title than a code, and
# guessing wrong toward "code" costs a search the viewer asked for.
_CODE_SHAPE = re.compile(r"^[A-Z0-9]{4,12}$")

# How many hits fit before the keyboard becomes a wall. Competitors paginate at 10; 8 keeps the message
# readable on a phone without scrolling past the buttons.
_MAX_HITS = 8


def _looks_like_code(text: str) -> bool:
    return bool(_CODE_SHAPE.match(text.strip().upper()))


def _title_button(title: str, numeric_id: int) -> InlineKeyboardButton:
    """Open the cinema at this title. WebApp over HTTPS, plain URL on a dev host (Telegram rejects http WebApps)."""
    url = f"{(settings.cinema_base_url or '').rstrip('/')}/code/{numeric_id}"
    label = title if len(title) <= 40 else title[:39] + "…"
    if url.startswith("https://"):
        from aiogram.types import WebAppInfo

        return InlineKeyboardButton(text=label, web_app=WebAppInfo(url=url))
    return InlineKeyboardButton(text=label, url=url)


async def search_titles(query: str, limit: int = _MAX_HITS) -> list[tuple[str, int]]:
    """(title, numeric_id) hits for a free-text query. Never raises — a search outage must not eat the message."""
    try:
        from core.db.queries.media_queries import search_media_content_by_title

        async with core_async_session() as core_db:
            rows = await search_media_content_by_title(core_db, query, limit=limit)
        return [(r.title, r.numeric_id) for r in rows if getattr(r, "numeric_id", None)]
    except Exception:  # noqa: BLE001
        logger.warning("search failed for %r", query, exc_info=True)
        return []


def _results_markup(hits: list[tuple[str, int]]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for title, numeric_id in hits:
        kb.row(_title_button(title, numeric_id))
    return kb.as_markup()


def _request_markup(query: str) -> InlineKeyboardMarkup:
    """ADR-023 #16: a miss becomes a demand signal instead of a dead end.

    The query is carried in the callback payload, so accepting the request needs no FSM state and survives the
    viewer wandering off and coming back.
    """
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text=t("btn.request_film"), callback_data=f"req:{query[:48]}"))
    return kb.as_markup()


# ─────────────────────────────── persistent menu labels ───────────────────────────────


def _labels(key: str) -> set[str]:
    """Every locale's rendering of one menu label.

    Pressing a reply-keyboard button SENDS ITS LABEL AS TEXT. Without this, tapping "🔍 Qidirish" would fall
    into the search catch-all below and search for the word "Qidirish" — the menu would appear broken while
    every component worked exactly as written.

    Resolved per call rather than frozen at import: locales reload at runtime (`i18n` recompiles a changed
    `.po`), and a label cached from before the reload would silently stop matching.
    """
    out: set[str] = set()
    for loc in SUPPORTED_LOCALES:
        token = set_locale(loc)
        try:
            out.add(t(key))
        finally:
            reset_locale(token)
    return out


def _is_menu(key: str):
    return lambda text: bool(text) and text.strip() in _labels(key)


# Registered BEFORE the catch-all: aiogram matches handlers in registration order.
@router.message(StateFilter(None), F.text.func(_is_menu("menu.search")))
async def on_menu_search(message: Message) -> None:
    await message.answer(t("search.prompt"))


@router.message(StateFilter(None), F.text.func(_is_menu("menu.help")))
async def on_menu_help(message: Message) -> None:
    await message.answer(t("help.guide"))


@router.message(StateFilter(None), F.text & ~F.text.startswith("/"))
async def on_plain_text(message: Message) -> None:
    """A bare code, or a search. Never silence — silence is what made the screenshot path a dead end."""
    text = (message.text or "").strip()
    if not text:
        return

    await get_or_create_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
        message.from_user.last_name,
    )

    if _looks_like_code(text):
        # Imported here rather than at module import: funnel imports this module's router indirectly through
        # the dispatcher, and a top-level import back into funnel would be circular.
        from .funnel import dispatch_promo_code

        if await dispatch_promo_code(message, text.upper()):
            return  # it was a real code and has been handled

    hits = await search_titles(text)
    if hits:
        await message.answer(t("search.results", query=text), reply_markup=_results_markup(hits))
    else:
        await message.answer(t("search.none", query=text), reply_markup=_request_markup(text))


@router.callback_query(F.data.startswith("req:"))
async def on_request_film(callback: CallbackQuery) -> None:
    """ADR-023 #16: record what the viewer wanted but could not find.

    Recorded as an analytics event rather than a new table: this is a signal to read in aggregate ("what are
    people asking for that we do not carry"), not state anything reads back per-user. The query text is the
    payload, so acquisition sees the demand in the viewer's own words.
    """
    query = (callback.data or "")[len("req:") :].strip()
    if not query:
        await callback.answer()
        return
    try:
        async with async_session() as db:
            await analytics.record(
                db,
                analytics.EVT_FILM_REQUESTED,
                user_ref=callback.from_user.id,
                query=query,
            )
    except Exception:  # noqa: BLE001 — the acknowledgement matters more than the measurement
        logger.warning("film request not recorded for %r", query, exc_info=True)
    await callback.answer(t("search.requested"), show_alert=True)
