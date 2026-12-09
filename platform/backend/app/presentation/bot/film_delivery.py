"""Bot delivery: reel code → gate → copy_message from storage (ADR-027 POC)."""

from __future__ import annotations

import asyncio
import logging
from enum import StrEnum

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from core.constants.bridge_id import format_bridge_id

from app import analytics
from app.composition.access import gate_channels_for
from app.modules.access_entitlement.infrastructure import gate_intent
from app.config import get_settings
from app.infrastructure.core_store import core_async_session
from app.infrastructure.database import async_session
from app.modules.access_entitlement.domain.entitlement import (
    AccessPolicy,
    Decision,
    EntitlementContext,
    RequiredAction,
    ViewerIdentity,
    parse_access_policy,
)
from app.modules.access_entitlement.application.entitlement import ChannelMembershipGate, EntitlementService
from app.modules.access_entitlement.infrastructure.telegram_membership import default_membership_check
from app.composition.access import default_gates
from app.modules.access_entitlement.domain.gate_slots import GateChannel
from app.modules.access_entitlement.application.gate_channels import own_channel_link
from app.infrastructure.models import PublicTitle
from app.modules.access_entitlement.infrastructure.public_titles import get_public_title, get_watchable_public_title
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
from app.composition.access import entitlement_service

# Live membership re-check on the join-resume path: bounded, so a slow Telegram call cannot hold the update
# handler (and the intent it is about to consume) open for long.
WATCH_MEMBERSHIP_TIMEOUT_SEC = 8.0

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


async def watch_membership(channel_id: int, telegram_id: int) -> bool:
    """Live membership for the join-resume path: the same pool check and breaker as the gate, with a timeout."""
    return await asyncio.wait_for(default_membership_check(channel_id, telegram_id), WATCH_MEMBERSHIP_TIMEOUT_SEC)


def _watch_service() -> EntitlementService:
    """Admission for the join-resume path. Same gates as everywhere else, except the channel gate: no per-viewer
    cooldown (ADR-016), because a viewer who joins several channels in a row must not be refused by the
    verify-spam guard. The membership breaker and the timeout still apply."""
    gates = default_gates()
    gates[AccessPolicy.CHANNEL_GATED] = ChannelMembershipGate(is_member=watch_membership)
    return EntitlementService(gates=gates)


async def _gate_channels(policy: AccessPolicy | None, telegram_id: int) -> list[GateChannel]:
    """The chats this viewer must join for this policy (only CHANNEL_GATED has any); shared with the site."""
    if policy != AccessPolicy.CHANNEL_GATED:
        return []
    async with async_session() as db:
        return await gate_channels_for(db, telegram_id)


async def _evaluate_access(tezkino_id: str, telegram_id: int) -> tuple[PublicTitle | None, Decision | None]:
    async with async_session() as db:
        entry = await get_public_title(db, tezkino_id)
    if not entry:
        return None, None
    policy = parse_access_policy(entry.access_policy)
    if policy is None:
        logger.warning("unknown access_policy on title %s: %r", tezkino_id, entry.access_policy)
        return entry, Decision.denied("unknown_policy")
    channels = await _gate_channels(policy, telegram_id)
    ctx = EntitlementContext(
        content_id=tezkino_id,
        access_policy=policy,
        viewer=ViewerIdentity(telegram_id=telegram_id),
        required_channels=tuple(c.chat_id for c in channels),
    )
    decision = await entitlement_service.evaluate(ctx)
    return entry, decision


def _check_unavailable_text(decision: Decision) -> str | None:
    """A non-answer from the gate is not \"not a member\": Telegram could not decide, or the viewer must wait."""
    if decision.reason == "membership_check_failed":
        return t("film.gate_check_unavailable")
    if decision.retry_after:
        return t("film.gate_wait", seconds=decision.retry_after)
    return None


def _gate_markup(channels: list[GateChannel]) -> InlineKeyboardBuilder:
    """One button per required chat. A single configured channel keeps the existing text and link."""
    kb = InlineKeyboardBuilder()
    if len(channels) <= 1 and not any(c.is_slot for c in channels):
        kb.row(
            InlineKeyboardButton(text=t("btn.join_channel"), url=channels[0].url if channels else own_channel_link()[1])
        )
        return kb
    for channel in channels:
        if channel.is_slot:
            kb.row(InlineKeyboardButton(text=channel.title, url=channel.url))
        else:
            kb.row(InlineKeyboardButton(text=t("btn.join_channel"), url=channel.url))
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
        wait_text = _check_unavailable_text(decision)
        if wait_text is not None:
            await message.answer(wait_text)
            return True
        if decision.required_action == RequiredAction.JOIN_CHANNEL:
            channels = await _gate_channels(parse_access_policy(getattr(entry, "access_policy", None)), user.id)
            try:
                async with async_session() as db:
                    await gate_intent.remember(db, user.id, tezkino_id)
            except Exception:  # noqa: S110
                pass
            text_key = "film.gate_join_many" if len(channels) > 1 else "film.gate_join"
            await message.answer(
                t(text_key, title=title),
                reply_markup=_gate_markup(channels).as_markup(),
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


class ResumeOutcome(StrEnum):
    """What the join-resume did. Only DELIVERED means the viewer has the film; DENIED sends nothing at all."""

    DELIVERED = "delivered"
    DENIED = "denied"  # not admitted right now (or unknown policy): no "ready" message, no link
    LINK_ONLY = "link_only"  # not a Telegram copy, or the copy failed: the caller sends the cinema link


async def resume_film_after_gate(bot: Bot, telegram_id: int, tezkino_id: str) -> ResumeOutcome:
    """Gate join resume: copy the default quality if telegram-backed AND this viewer is admitted right now.

    The admission check comes first and is live: a viewer who left a chat after joining it is not sent the film.
    """
    async with async_session() as db:
        entry = await get_watchable_public_title(db, tezkino_id)
    if not entry or getattr(entry, "source_type", None) != "telegram":
        return ResumeOutcome.LINK_ONLY
    ctx_policy = parse_access_policy(getattr(entry, "access_policy", None))
    if ctx_policy is None:
        return ResumeOutcome.DENIED
    async with async_session() as db:
        channels = await gate_channels_for(db, telegram_id) if ctx_policy == AccessPolicy.CHANNEL_GATED else []
    decision = await _watch_service().evaluate(
        EntitlementContext(
            content_id=tezkino_id,
            access_policy=ctx_policy,
            viewer=ViewerIdentity(telegram_id=telegram_id),
            required_channels=tuple(c.chat_id for c in channels),
        )
    )
    if not decision.allow:
        return ResumeOutcome.DENIED
    if not await copy_film_to_chat(bot, chat_id=telegram_id, entry=entry):
        return ResumeOutcome.LINK_ONLY
    title = getattr(entry, "title", None) or tezkino_id
    qualities = list_telegram_qualities(entry)
    q = "720p"
    markup = _quality_markup(tezkino_id, qualities, q) if len(qualities) > 1 else None
    await bot.send_message(telegram_id, t("gate.resumed_with_title", title=title), reply_markup=markup)
    return ResumeOutcome.DELIVERED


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
        wait_text = _check_unavailable_text(decision)
        await callback.answer(wait_text or t("film.gate_required"), show_alert=True)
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
