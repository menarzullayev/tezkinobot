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

from app.composition.access import gate_channels_for
from app.modules.access_entitlement.infrastructure import gate_intent
from app.modules.access_entitlement.infrastructure import gate_slots
from app.presentation.bot.locale import resolve_user_locale
from app.config import get_settings
from app.modules.access_entitlement.application.entitlement import membership_rate_limiter
from app.infrastructure.core_store import core_async_session
from app.infrastructure.database import async_session
from .film_delivery import watch_membership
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


async def _send_check_unavailable(bot: Bot, telegram_id: int) -> None:
    token = set_locale(await resolve_user_locale(telegram_id))
    try:
        await bot.send_message(telegram_id, t("film.gate_check_unavailable"))
    except Exception:
        logger.info("gate_watch: could not send the retry text to %s", telegram_id, exc_info=True)
    finally:
        reset_locale(token)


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
    # The join changed what this viewer is a member of: a re-tap right after it must be a fresh check.
    membership_rate_limiter.reset(user.id)

    # Each step is the same rule the site uses (`required_gate_channels`).
    #
    # 1. Billing is first and per PERSON: a join to a sold slot is credited whether or not a film is pending.
    #    A repeat returns False. This is the only write on this path.
    # 2. Only a chat the viewer must join can move the film on; anything else leaves the intent alone.
    # 3. Only when a film is pending: every OTHER required chat is checked live. The viewer may have left a
    #    chat since they joined it, so no billing record is trusted here. At most three checks (the list has at
    #    most four chats and this one is the event itself). The intent is not consumed until every chat passes.
    # 4. Consume (atomic, delete-on-read), then resume. Resume re-checks admission before it copies.
    try:
        async with async_session() as db:
            await gate_slots.record_join(db, event.chat.id, user.id)
            channels = await gate_channels_for(db, user.id)
            if event.chat.id not in {c.chat_id for c in channels}:
                return
            if not await gate_intent.peek(db, user.id):
                return  # nothing waiting: the join is billed, nothing else to do

        for channel in channels:
            if channel.chat_id == event.chat.id:
                continue  # Telegram's own event: this viewer is a member of this chat now
            try:
                member = await watch_membership(channel.chat_id, user.id)
            except Exception:
                # Telegram could not answer: that is not "not a member". The intent stays; the viewer is told to retry.
                logger.warning("gate_watch: live membership check failed for %s", user.id, exc_info=True)
                await _send_check_unavailable(bot, user.id)
                return
            if not member:
                return  # still owes at least one chat: the intent stays in place

        async with async_session() as db:
            content_ref = await gate_intent.consume(db, user.id)
    except Exception:
        logger.warning("gate_watch: join handling failed for %s", user.id, exc_info=True)
        return

    if not content_ref:
        return  # joined without a pending intent — nothing to resume, stay quiet

    from .film_delivery import ResumeOutcome, resume_film_after_gate

    try:
        outcome = await resume_film_after_gate(bot, user.id, content_ref)
    except Exception:
        # Admission could not be established: fail closed. No "ready" message for a film that was not granted.
        logger.warning("gate_watch: resume failed for %r; nothing sent", content_ref, exc_info=True)
        return
    if outcome is ResumeOutcome.DELIVERED:
        logger.info("gate_watch: copy resumed %r for %s after channel join", content_ref, user.id)
        return
    if outcome is ResumeOutcome.DENIED:
        logger.info("gate_watch: %s not admitted to %r after join; nothing sent", user.id, content_ref)
        return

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
