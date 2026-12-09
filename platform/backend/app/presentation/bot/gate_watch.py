"""Deliver the remembered film the moment the viewer joins the gate channel (ADR-023 #6/#7).

The gate is the funnel's most expensive step, and its worst property is that passing it requires LEAVING the
product: the viewer is in the Mini App, taps play, is told to join a channel, and switches to Telegram. By the
time they are a member, the screen that knew what they wanted is gone.

Every Uzbek competitor bot captured on 2026-07-20 handles this by making the viewer start over — re-enter the
code, find the film again. Six of them put a "✅ Tekshirish" button on the gate screen, which still requires
the viewer to come back and press it.

This module removes both steps. Telegram already tells us when someone joins a channel we administer
(``chat_member`` update); `gate_intent` already remembers what they were blocked on. So the join itself is the
signal: no button, no retyping, and the film arrives while the viewer is still in Telegram where they joined.

PRECONDITION: the bot must be an ADMIN of ``ENTITLEMENT_CHANNEL_ID``. Telegram only sends `chat_member` for
chats where the bot is an administrator. Without that this handler is simply never called — the Mini App's own
retry still works, so the gate degrades to the industry-standard behaviour rather than breaking.

aiogram resolves `allowed_updates` from the registered handlers, so registering this router is what makes
Telegram send `chat_member` at all; it is NOT delivered by default.
"""

from __future__ import annotations

import logging

from aiogram import Bot, Router
from aiogram.filters.chat_member_updated import JOIN_TRANSITION, ChatMemberUpdatedFilter
from aiogram.types import ChatMemberUpdated, InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app import gate_intent, gate_slots
from app.bot_common import resolve_user_locale
from app.config import get_settings
from app.infrastructure.core_store import core_async_session
from app.infrastructure.database import async_session
from .i18n import reset_locale, set_locale, t

logger = logging.getLogger("tezkino.tgbot.gate_watch")
router = Router(name="gate_watch")
settings = get_settings()


async def _title_url(content_ref: str) -> tuple[str, str | None]:
    """Resolve a stored tezkino_id to a cinema deep link and title.

    The cinema routes on the numeric code (``/code/:numericId``), while the intent stores the tezkino_id —
    they are bridged by ``MediaContent.custom_code == tezkino_id`` (ADR-012 A1). If that lookup fails for any
    reason the caller still gets a usable link to the cinema root: landing on the catalogue is a far better
    outcome than sending nothing, and the viewer has just joined precisely to browse it.
    """
    base = (settings.cinema_base_url or "").rstrip("/")
    try:
        from core.db.queries.media_queries import get_media_content_by_custom_code

        async with core_async_session() as core_db:
            content = await get_media_content_by_custom_code(core_db, content_ref)
        if content is not None and content.numeric_id:
            return f"{base}/code/{content.numeric_id}", getattr(content, "title", None)
    except Exception:
        logger.warning("gate_watch: could not resolve %r to a cinema link", content_ref, exc_info=True)
    return base, None


def _keyboard(url: str, label: str) -> InlineKeyboardMarkup:
    """WebApp button when the cinema is HTTPS, plain URL otherwise (Telegram rejects http:// WebApps)."""
    kb = InlineKeyboardBuilder()
    if url.startswith("https://"):
        from aiogram.types import WebAppInfo

        kb.row(InlineKeyboardButton(text=label, web_app=WebAppInfo(url=url)))
    else:
        kb.row(InlineKeyboardButton(text=label, url=url))
    return kb.as_markup()


@router.chat_member(ChatMemberUpdatedFilter(member_status_changed=JOIN_TRANSITION))
async def on_channel_join(event: ChatMemberUpdated, bot: Bot) -> None:
    """Someone joined a chat we administer — if they were waiting on a film, send it now.

    Fails silently by design. This is an unprompted courtesy message; if anything goes wrong the viewer still
    has the working Mini App retry, and a raised exception here would only spam the polling supervisor.
    """
    user = event.new_chat_member.user
    if user is None or user.is_bot:
        return

    # ADR-023 #5/#10: credit the join to its partner slot first. This is the BILLABLE event, and it happens
    # whether or not the viewer had a film pending — settling on actual joins (CPA) is what keeps premium
    # skips from quietly shortchanging partners. A chat that is not a sold slot is a no-op lookup.
    try:
        async with async_session() as db:
            # Billing first, and per PERSON: a repeat join returns False because it is already invoiced.
            await gate_slots.record_join(db, event.chat.id, user.id)

            # Resuming is NARROWER than billing, on two axes.
            #
            # 1. Only a gate chat may consume the intent. The bot administers other chats (storage, test
            #    groups); consuming there would silently burn the intent, so the viewer's later join to the
            #    real gate would deliver nothing — the exact failure this feature exists to prevent.
            # 2. Only the LAST of the viewer's assigned slots may consume it. They are asked to join up to
            #    three, each arriving as its own update; announcing "your film is ready" after the first would
            #    hand them a link the gate still refuses, which is worse than staying quiet.
            assigned = await gate_slots.slots_for_viewer(db, user.id)
            own_channel = settings.entitlement_channel_id
            if assigned:
                if event.chat.id not in {sl.chat_id for sl in assigned}:
                    return
                joined = await gate_slots.joined_chat_ids(db, user.id)
                if not {sl.chat_id for sl in assigned} <= joined:
                    return  # still owes at least one — stay quiet until the set is complete
            elif not (own_channel and event.chat.id == own_channel):
                return

            content_ref = await gate_intent.consume(db, user.id)
    except Exception:
        logger.warning("gate_watch: join handling failed for %s", user.id, exc_info=True)
        return

    if not content_ref:
        return  # joined without a pending intent — nothing to resume, stay quiet

    from .film_delivery import resume_film_after_gate

    try:
        if await resume_film_after_gate(bot, user.id, content_ref):
            logger.info("gate_watch: copy resumed %r for %s after channel join", content_ref, user.id)
            return
    except Exception:
        logger.warning("gate_watch: copy resume failed for %r", content_ref, exc_info=True)

    url, title = await _title_url(content_ref)

    token = set_locale(await resolve_user_locale(user.id))
    try:
        text = t("gate.resumed_with_title", title=title) if title else t("gate.resumed")
        markup = _keyboard(url, t("btn.watch_now"))
    finally:
        reset_locale(token)

    try:
        await bot.send_message(user.id, text, reply_markup=markup)
        logger.info("gate_watch: resumed %r for %s after channel join", content_ref, user.id)
    except Exception:
        logger.info("gate_watch: could not message %s after join", user.id, exc_info=True)
