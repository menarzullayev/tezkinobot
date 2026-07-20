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
from typing import Optional

from aiogram import F, Router
from aiogram.enums import ChatType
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

# Private chats only — the same scoping every other router already has (`funnel.py`). Without it this
# catch-all would answer plain text in ANY group the bot is added to, searching the catalogue for ordinary
# conversation. It also guarantees `from_user` is set on every routed update.
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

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


async def resolve_film_code(code: str) -> Optional[tuple[str, int, str]]:
    """A typed reel code → (title, numeric_id, platform), or None (ADR-024).

    This is the reel funnel's real entry: the viewer types the number printed on an Instagram/TikTok/YouTube
    reel, and the platform it resolves to is the attribution we came here for. Never raises — a core-store
    hiccup must not eat the message; the caller falls through to promo/search.
    """
    try:
        from core.db.queries.code_queries import resolve_code

        async with core_async_session() as core_db:
            result = await resolve_code(core_db, code)
        if result is None:
            return None
        content, platform = result
        numeric_id = getattr(content, "numeric_id", None)
        if not numeric_id:
            return None  # cannot route to the cinema without an id
        return content.title, numeric_id, str(platform)
    except Exception:  # noqa: BLE001
        logger.warning("film-code resolve failed for %r", code, exc_info=True)
        return None


async def deliver_film(message: Message, title: str, numeric_id: int, platform: str) -> None:
    """Route a resolved reel code to the film, and record which platform drove the viewer (the attribution).

    The film is gated at PLAY (ADR-011), so this just opens the cinema at the title — the gate applies there.
    The analytics event is the whole point of per-platform codes: it separates an Instagram arrival from a
    TikTok one. Recording is best-effort and must never block delivery.
    """
    try:
        async with async_session() as db:
            await analytics.record(
                db,
                analytics.EVT_CODE_ENTRY,
                user_ref=message.from_user.id,
                content_ref=str(numeric_id),
                platform=platform,
            )
    except Exception:  # noqa: BLE001 — the film matters more than the measurement
        logger.warning("code entry not recorded (%s, %s)", numeric_id, platform, exc_info=True)

    kb = InlineKeyboardBuilder()
    kb.row(_title_button(t("btn.watch"), numeric_id))
    await message.answer(t("code.found", title=title), reply_markup=kb.as_markup())


def _request_payload(query: str) -> str:
    """`req:<query>` trimmed to fit Telegram's callback_data limit, which is 64 BYTES — not characters.

    Slicing characters was wrong in exactly the market this serves: Uzbek Cyrillic and Russian are two bytes
    per character, so a 31-character title already overflows and Telegram rejects the whole message. The
    viewer then gets NO reply at all — the same silence this module exists to remove, on the path where we
    have the least to offer them.
    """
    budget = 64 - len("req:")
    encoded = query.encode("utf-8")[:budget]
    # A truncation can land mid-character; drop the partial tail rather than emit invalid UTF-8.
    return "req:" + encoded.decode("utf-8", errors="ignore")


def _request_markup(query: str) -> InlineKeyboardMarkup:
    """ADR-023 #16: a miss becomes a demand signal instead of a dead end.

    The query is carried in the callback payload, so accepting the request needs no FSM state and survives the
    viewer wandering off and coming back.
    """
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text=t("btn.request_film"), callback_data=_request_payload(query)))
    return kb.as_markup()


# ─────────────────────────────── persistent menu labels ───────────────────────────────


def _labels(key: str) -> set[str]:
    """Every form of one menu label that Telegram might send back.

    Pressing a reply-keyboard button SENDS ITS LABEL AS TEXT — so this set is what the handler matches on, and
    getting it wrong means the menu silently falls through to the search catch-all and searches for the word
    "Qidirish".

    BOTH forms are included, and that is the whole point. The send boundary (`tgbot._brand_button`) moves a
    COVERED leading emoji off every button label into `icon_custom_emoji_id` and STRIPS it from the text —
    including on reply keyboards. So the viewer's client holds "Qidirish" while the catalogue says
    "🔍 Qidirish", and matching only the catalogue form never matches anything. Whether a given glyph is
    covered depends on the emoji base, which is data, so both forms are always accepted rather than trying to
    predict which one shipped.

    Resolved per call rather than frozen at import: locales reload at runtime (`i18n` recompiles a changed
    `.po`), and a label cached from before a reload would silently stop matching.
    """
    out: set[str] = set()
    for loc in SUPPORTED_LOCALES:
        token = set_locale(loc)
        try:
            raw = t(key)
        finally:
            reset_locale(token)
        out.add(raw)
        out.add(_without_leading_emoji(raw))
    return {x for x in out if x}


def _without_leading_emoji(text: str) -> str:
    """The label as the send boundary rewrites it: leading covered glyph and one following space removed."""
    # Lazy import: `tgbot/__init__` imports this module's router, so a top-level import would be circular.
    from . import _leading_emoji_pattern

    pattern = _leading_emoji_pattern()
    if pattern is None:
        return text
    match = pattern.match(text)
    if match is None:
        return text
    return text[match.end() :].lstrip()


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

    # ADR-024: a reel FILM code, tried FIRST and OUTSIDE the code-shape gate. Film codes can be 3-digit
    # numbers (below the promo shape's 4-char floor) or custom codes with dashes ("TIK-TITANIK", which the
    # `[A-Z0-9]` shape rejects), so gating on `_looks_like_code` would miss them. This is one exact,
    # indexed-unique lookup — cheap enough to try on any message — and it is what the per-platform scheme is
    # for: it delivers the film AND records which platform drove the viewer.
    film = await resolve_film_code(text)
    if film is not None:
        await deliver_film(message, *film)
        return

    if _looks_like_code(text):
        # Imported here rather than at module import: funnel imports this module's router indirectly through
        # the dispatcher, and a top-level import back into funnel would be circular.
        from .funnel import dispatch_promo_code

        try:
            if await dispatch_promo_code(message, text.upper()):
                return  # it was a real code and has been handled
        except Exception:  # noqa: BLE001
            # A promo-store failure must NOT eat the message. The code shape is broad on purpose — a
            # one-word title like "INTERSTELLAR" is 12 uppercase characters and takes this branch — so a
            # database hiccup here would silence ordinary SEARCHES, which is the exact dead end this module
            # exists to remove. Fall through and answer with what we can.
            logger.warning("promo lookup failed for %r; falling through to search", text, exc_info=True)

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
