"""aiogram user-settings Router — the `/language` UI-locale picker (ADR-019 bot i18n).

`/language` shows one inline button per supported locale (label = that language's own native name, so a new
`messages.ftl` auto-appears in the menu — see :func:`app.presentation.bot.i18n.ordered_locales`). Tapping a button persists the choice
on ``User.language`` and confirms in the NEWLY chosen language. The picker prompt itself renders in the user's
CURRENT locale (set by :class:`app.presentation.bot.middleware.LocaleMiddleware`).

Module name is ``usersettings`` (not ``settings``) to avoid shadowing the ``settings = get_settings()`` config
object bound in :mod:`app.presentation.bot`. Thin surface only: the DB write lives in
:func:`app.presentation.bot.locale.set_user_language` (ADR-003).
"""

import logging

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InaccessibleMessage, InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.modules.identity_auth.infrastructure.users import get_or_create_user
from app.presentation.bot.locale import set_user_language
from . import i18n as _i18n
from .i18n import ordered_locales, t

logger = logging.getLogger("tezkino.tgbot.usersettings")

router = Router(name="usersettings")

# Private-chat only (parity with the funnel / File Manager routers) — guarantees `from_user` is set.
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

_SETLANG_PREFIX = "setlang:"


def _language_keyboard() -> InlineKeyboardMarkup:
    """One button per supported locale, labelled with that language's own native name (built dynamically)."""
    kb = InlineKeyboardBuilder()
    for locale in ordered_locales():
        # locale=locale → the native name in ITS OWN language (🇷🇺 Русский, 🇬🇧 English, …), independent of the
        # user's current UI locale. A newly dropped `messages.ftl` that fills `language.native_name` auto-appears here.
        kb.row(
            InlineKeyboardButton(
                text=t("language.native_name", locale=locale), callback_data=f"{_SETLANG_PREFIX}{locale}"
            )
        )
    return kb.as_markup()


@router.message(Command("language"))
async def language_command(message: Message) -> None:
    """/language — choose the bot UI language. Prompt renders in the user's current locale."""
    user = message.from_user
    if user is None:
        return
    await get_or_create_user(user.id, user.username, user.first_name, user.last_name)
    await message.answer(t("settings.language.title"), reply_markup=_language_keyboard())


@router.callback_query(F.data.startswith(_SETLANG_PREFIX))
async def set_language_callback(callback: CallbackQuery) -> None:
    """Persist the chosen locale and confirm in the NEW language. A stale/unsupported code is dismissed."""
    code = (callback.data or "")[len(_SETLANG_PREFIX) :]
    if code not in _i18n.SUPPORTED_LOCALES:  # read live (N1): a `messages.ftl` removed via reload() is rejected too
        await callback.answer()
        return
    # The user pressed a button on a message the bot sent them, so a row exists; upsert defensively anyway.
    user = callback.from_user
    if user is None:
        await callback.answer()
        return
    await get_or_create_user(user.id, user.username, user.first_name, user.last_name)
    await set_user_language(user.id, code)
    # Render the confirmation in the CHOSEN locale (the middleware set the contextvar to the OLD one for this update).
    message = callback.message
    if message is not None and not isinstance(message, InaccessibleMessage):
        await message.edit_text(t("settings.language.changed", locale=code))
    await callback.answer()
