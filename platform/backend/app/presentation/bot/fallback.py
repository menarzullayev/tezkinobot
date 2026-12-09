"""Terminal callback fallback — dismiss a stale/unknown inline-keyboard tap so the client spinner stops.

Registered LAST in :func:`app.presentation.bot.build_dispatcher`, after the funnel and File Manager routers. When an old
cached inline keyboard's callback scheme has since changed (a button whose ``callback_data`` no live handler
matches any more), the Telegram client keeps a loading spinner on that button until *something* answers the
callback. This router is that something: it answers every otherwise-unhandled callback and logs it, so a schema
change never leaves a user staring at a hung button. The in-handler digit guards in ``filemanager`` cover the
other half — a stale ``folder:abc`` still matches the ``folder:`` prefix handler, which validates the id itself.
"""

import logging

from aiogram import Router
from aiogram.types import CallbackQuery

from .i18n import t

logger = logging.getLogger("tezkino.tgbot.fallback")

router = Router(name="fallback")


@router.callback_query()
async def dismiss_stale_callback(callback: CallbackQuery) -> None:
    """Answer + log any callback no other router handled (stale/renamed callback scheme)."""
    from_id = callback.from_user.id if callback.from_user else None
    logger.info("unhandled callback dismissed: data=%r from=%s", callback.data, from_id)
    await callback.answer(t("stale.button"))
