"""Human-latency reply helper for the aiogram funnel — the cold-visitor first impression.

A bot that answers *instantly* reads as a machine. For the highest-payoff funnel moments (the ``/start``
first impression from an Instagram/TikTok visitor, a promo redemption, ``/help``) we mimic a human operator:
mark the message seen, show a TYPING chat action, pause a short length-proportional latency, then send.

Deliberately narrow: only the first-impression / funnel replies use :func:`typed_answer`. File Manager
operations answer instantly — there the user wants speed, not theatre.

The effect is cosmetic and MUST never block a reply: if the read / chat-action fails (blocked bot, network
blip) we log at debug and still send. The ``asyncio.sleep`` is safe inside an async handler — it yields to the
event loop rather than blocking it.
"""

import asyncio
import logging

from aiogram import Bot
from aiogram.enums import ChatAction
from aiogram.types import Message

logger = logging.getLogger("tezkino.tgbot.interactions")

# Latency band. The previous values (min 1.0s, 2.5s cap, 60 chars/s) claimed to scale with reply length but
# saturated at just 91 characters — so EVERY typed reply paused the full 2.5s, including the /start welcome
# and the promo-code payoff, i.e. the two highest-intent moments in the funnel. Measured 2026-07-20: 2500ms
# of deliberate sleep against ~100ms of actual server work.
#
# These values keep the effect while making it real: the curve stays proportional up to ~360 characters
# (longer than any onboarding screen) instead of flat-lining immediately.
_MIN_LATENCY_S = 0.3
_MAX_LATENCY_S = 1.2
_CHARS_PER_SECOND = 400.0


def _human_latency(text: str) -> float:
    """A short, length-proportional pause (seconds) that reads as a human typing.

    Bounded to [``_MIN_LATENCY_S``, ``_MAX_LATENCY_S``]. The band must stay wide enough that ordinary replies
    land INSIDE it — a curve that saturates at every realistic length is a constant delay wearing a
    proportional costume, which is exactly the bug this replaces.
    """
    return min(_MIN_LATENCY_S + len(text) / _CHARS_PER_SECOND, _MAX_LATENCY_S)


async def _mark_seen(message: Message, bot: Bot) -> None:
    """Best-effort 'seen' tick. The Bot API can only mark *business-connection* messages read; a plain DM has
    no such method, so we no-op there rather than fire a call that would always fail."""
    business_id = message.business_connection_id
    if business_id:
        await bot.read_business_message(
            business_connection_id=business_id,
            chat_id=message.chat.id,
            message_id=message.message_id,
        )


async def typed_answer(message: Message, text: str, **kwargs) -> Message:
    """Answer ``message`` the way a human would: mark seen, show TYPING, pause briefly, then reply.

    Use ONLY on high-payoff funnel replies (see module docstring); File Manager stays instant. ``kwargs`` are
    forwarded to ``message.answer`` (e.g. ``reply_markup``). Degrades gracefully — a failed pre-send effect is
    logged and the reply is sent anyway, so the funnel never breaks for the sake of the effect.
    """
    bot = message.bot  # always bound while a handler is running; narrowed here for the pre-send effect
    if bot is not None:
        try:
            await _mark_seen(message, bot)
            await bot.send_chat_action(message.chat.id, ChatAction.TYPING)
            await asyncio.sleep(_human_latency(text))
        except Exception:  # noqa: BLE001 — the effect is cosmetic; never let it block the reply
            logger.debug("typed_answer pre-send effect failed; sending without it", exc_info=True)
    return await message.answer(text, **kwargs)
