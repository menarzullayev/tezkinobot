"""Bot delivery: reel code → gate → copy_message from storage (ADR-027 POC)."""

from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from core.constants.bridge_id import format_bridge_id

from app import analytics, gate_intent
from app.config import get_settings
from app.infrastructure.core_store import core_async_session
from app.infrastructure.database import async_session
from app.entitlement import (
    Decision,
    EntitlementContext,
    EntitlementService,
    RequiredAction,
    ViewerIdentity,
    parse_access_policy,
)
from app.infrastructure.models import PublicTitle
from app.public_titles import get_public_title, get_watchable_public_title
from app.infrastructure.telegram_variants import (
    list_telegram_qualities,
    normalize_quality_label,
    pick_telegram_message_id,
)
from .i18n import t

logger = logging.getLogger("tezkino.tgbot.film_delivery")
router = Router(name="film_delivery")
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)
settings = get_settings()
entitlement_service = EntitlementService()

_QUALITY_BTN = {
    "480p": "btn.quality_480p",
    "720p": "btn.quality_720p",
    "1080p": "btn.quality_1080p",
}


async def resolve_tezkino_id(numeric_id: int) -> str:
    try:
        from core.db.queries.media_queries import get_media_content_by_numeric_id

        async with core_async_session() as core_db:
            content = await get_media_content_by_numeric_id(core_db, numeric_id)
        if content and content.custom_code:
            return str(content.custom_code)
    except Exception:
        logger.warning("tezkino_id resolve failed for numeric_id=%s", numeric_id, exc_info=True)
    return format_bridge_id(numeric_id)


async def _evaluate_access(tezkino_id: str, telegram_id: int) -> tuple[PublicTitle | None, Decision | None]:
    async with async_session() as db:
        entry = await get_public_title(db, tezkino_id)
    if not entry:
        return None, None
    policy = parse_access_policy(entry.access_policy)
    if policy is None:
        logger.warning("unknown access_policy on title %s: %r", tezkino_id, entry.access_policy)
        return entry, Decision.denied("unknown_policy")
    ctx = EntitlementContext(
        content_id=tezkino_id,
        access_policy=policy,
        viewer=ViewerIdentity(telegram_id=telegram_id),
    )
    decision = await entitlement_service.evaluate(ctx)
    return entry, decision


def _gate_markup() -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    url = settings.entitlement_channel_url or "https://t.me/tezkinotop"
    kb.row(InlineKeyboardButton(text=t("btn.join_channel"), url=url))
    return kb


def _quality_markup(tezkino_id: str, qualities: list[str], active: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for q in qualities:
        label_key = _QUALITY_BTN.get(q, "btn.quality_720p")
        prefix = "✓ " if q == active else ""
        kb.button(text=f"{prefix}{t(label_key)}", callback_data=f"fq:{tezkino_id}:{q}")
    kb.adjust(3)
    return kb.as_markup()


async def copy_film_to_chat(
    bot: Bot,
    *,
    chat_id: int,
    entry: object,
    quality: str | None = None,
) -> bool:
    msg_id = pick_telegram_message_id(entry, quality=quality)
    if not msg_id:
        return False
    storage_chat = getattr(entry, "chat_id", None) or settings.telegram_storage_channel_id
    try:
        await bot.copy_message(
            chat_id=chat_id,
            from_chat_id=storage_chat,
            message_id=msg_id,
        )
        return True
    except Exception:
        logger.warning(
            "copy_message failed chat=%s storage=%s msg=%s",
            chat_id,
            storage_chat,
            msg_id,
            exc_info=True,
        )
        return False


async def deliver_film_copy(
    message: Message,
    title: str,
    numeric_id: int,
    platform: str,
    *,
    quality: str | None = None,
) -> bool:
    """Try Telegram storage copy delivery. Returns True if handled (even gate deny)."""
    tezkino_id = await resolve_tezkino_id(numeric_id)
    async with async_session() as db:
        entry = await get_watchable_public_title(db, tezkino_id)
    if not entry or getattr(entry, "source_type", None) != "telegram":
        return False

    user = message.from_user
    if user is None:
        return False

    _, decision = await _evaluate_access(tezkino_id, user.id)
    if decision is not None and not decision.allow:
        if decision.required_action == RequiredAction.JOIN_CHANNEL:
            try:
                async with async_session() as db:
                    await gate_intent.remember(db, user.id, tezkino_id)
            except Exception:  # noqa: S110
                pass
            await message.answer(
                t("film.gate_join", title=title),
                reply_markup=_gate_markup().as_markup(),
            )
            return True
        if decision.required_action == RequiredAction.LOGIN:
            await message.answer(t("film.login_required"))
            return True
        return False  # any other non-allowed decision: back to the cinema button

    q = normalize_quality_label(quality or "") or "720p"
    if message.bot is None or not await copy_film_to_chat(message.bot, chat_id=message.chat.id, entry=entry, quality=q):
        return False

    try:
        async with async_session() as db:
            await analytics.record(
                db,
                analytics.EVT_CODE_ENTRY,
                user_ref=user.id,
                content_ref=str(numeric_id),
                platform=platform,
            )
    except Exception:  # noqa: S110
        pass

    qualities = list_telegram_qualities(entry)
    markup = _quality_markup(tezkino_id, qualities, q) if len(qualities) > 1 else None
    await message.answer(t("film.delivered", title=title, quality=q), reply_markup=markup)
    return True


async def resume_film_after_gate(bot: Bot, telegram_id: int, tezkino_id: str) -> bool:
    """Gate join resume: copy default quality if telegram-backed."""
    async with async_session() as db:
        entry = await get_watchable_public_title(db, tezkino_id)
    if not entry or getattr(entry, "source_type", None) != "telegram":
        return False
    if not await copy_film_to_chat(bot, chat_id=telegram_id, entry=entry):
        return False
    title = getattr(entry, "title", None) or tezkino_id
    qualities = list_telegram_qualities(entry)
    q = "720p"
    markup = _quality_markup(tezkino_id, qualities, q) if len(qualities) > 1 else None
    await bot.send_message(telegram_id, t("gate.resumed_with_title", title=title), reply_markup=markup)
    return True


@router.callback_query(F.data.startswith("fq:"))
async def on_quality_pick(callback: CallbackQuery) -> None:
    data = (callback.data or "")[3:]
    parts = data.rsplit(":", 1)
    if len(parts) != 2:
        await callback.answer()
        return
    tezkino_id, quality = parts[0], parts[1]
    q = normalize_quality_label(quality)
    if not q:
        await callback.answer(t("film.quality_invalid"), show_alert=True)
        return

    async with async_session() as db:
        entry = await get_watchable_public_title(db, tezkino_id)
    if not entry or getattr(entry, "source_type", None) != "telegram":
        await callback.answer(t("film.not_available"), show_alert=True)
        return

    user = callback.from_user
    msg = callback.message
    if user is None or msg is None:
        await callback.answer()
        return

    _, decision = await _evaluate_access(tezkino_id, user.id)
    if decision is not None and not decision.allow:
        await callback.answer(t("film.gate_required"), show_alert=True)
        return

    if msg.bot is None or not await copy_film_to_chat(msg.bot, chat_id=msg.chat.id, entry=entry, quality=q):
        await callback.answer(t("film.copy_failed"), show_alert=True)
        return

    qualities = list_telegram_qualities(entry)
    markup = _quality_markup(tezkino_id, qualities, q)
    await callback.answer(t("film.quality_switched", quality=q))
    try:
        if isinstance(msg, Message):  # an inaccessible message cannot be edited; nothing to do
            await msg.edit_reply_markup(reply_markup=markup)
    except Exception:  # noqa: S110
        pass


# Private chats only — quality callbacks on copied films.
