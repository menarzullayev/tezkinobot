"""The bot's UI locale per user (presentation: it validates against the i18n catalogue).

Moved verbatim from app/bot_common.py (0007 item 2). Reads and writes User.language on their own session, as before.
"""

import logging

from app.modules.identity_auth.infrastructure import users

logger = logging.getLogger("tezkino.bot")


async def resolve_user_locale(telegram_id: int) -> str:
    """Resolve a user's bot UI locale for the locale middleware (ADR-019). Never raises.

    Reads ``User.language``; a missing row, an unset (NULL) language, or a value not in ``SUPPORTED_LOCALES``
    (e.g. a locale whose `messages.ftl` was removed) all resolve to the default ``uz``. First contact is therefore always
    uz — there is no auto ``language_code`` detection.
    """
    # Lazy import: bot_common is imported by the tgbot handlers, so importing tgbot.i18n at module top would risk
    # a circular import during package init. SUPPORTED_LOCALES can change on an i18n reload → read it live.
    from app.presentation.bot import i18n

    try:
        language = await users.language_of(telegram_id)
    except Exception:
        # update before the handler (which does its own DB work + error handling). Fall back to the default locale.
        logger.warning("resolve_user_locale DB read failed for %s — using default locale", telegram_id, exc_info=True)
        return i18n.DEFAULT_LOCALE
    if language and language in i18n.SUPPORTED_LOCALES:
        return language
    return i18n.DEFAULT_LOCALE


async def set_user_language(telegram_id: int, language: str) -> bool:
    """Persist a user's chosen bot UI language (the `/language` command). Returns True if a user row was updated.

    Validates ``language`` against ``SUPPORTED_LOCALES`` (raises ``ValueError`` otherwise) so a stale/forged
    callback can never write an unsupported code. The caller upserts the user first, so a False return only
    happens on a genuinely missing row.
    """
    from app.presentation.bot import i18n

    if language not in i18n.SUPPORTED_LOCALES:
        raise ValueError(f"unsupported locale: {language!r}")
    return await users.store_language(telegram_id, language)
