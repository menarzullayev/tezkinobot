"""Framework-neutral bot helpers — shared by the aiogram command layer.

These carry the bot's business logic (user upsert + core mirror, web/mini-app token minting, promo
redemption, formatting/sanitizing) with NO dependency on aiogram or pyrogram types. The Telegram surface
(keyboards, reply calls) lives in ``app/presentation/bot/*``; this module returns plain data so the same logic could back
any framework (ADR-003: business logic independent of the Telegram library).

Extracted from the former ``app/bot.py`` (pyrogram) during the aiogram-hybrid migration
(docs/superpowers/specs/2026-07-18-aiogram-hybrid-bot-design.md).
"""

import logging
import re
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity_auth.infrastructure.tokens import create_access_token
from app.modules.identity_auth.infrastructure.auth_session import get_auth_version
from .config import get_settings
from .core_identity import upsert_core_user
from app.infrastructure.core_store import core_async_session
from app.infrastructure.database import async_session
from app.infrastructure.models import User
from app.modules.access_entitlement.infrastructure.promo import PromoStatus
from app.modules.access_entitlement.infrastructure.promo import redeem as promo_redeem
from .time_utils import utcnow

settings = get_settings()
logger = logging.getLogger("tezkino.bot")


# ─────────────────────────────── formatters / sanitizers ───────────────────────────────


def format_size(size_bytes: int) -> str:
    """Format bytes to human readable size."""
    size = float(size_bytes)
    for unit in ["B", "KB", "MB", "GB"]:
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def format_duration(seconds: int) -> str:
    """Format seconds to human readable duration."""
    if not seconds:
        return ""
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m {secs}s"


def sanitize_filename(name: str) -> str:
    """Sanitize a filename against path-traversal / control-char injection and cap length."""
    if not name:
        return "unnamed_file"

    # Remove null bytes and path separators
    name = name.replace("\x00", "").replace("/", "_").replace("\\", "_")
    # Remove other dangerous characters
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name)
    # Remove leading/trailing dots and spaces (Windows issues)
    name = name.strip(". ")

    if len(name) > 255:
        if "." in name:
            ext = name.rsplit(".", 1)[-1][:10]  # Max 10 char extension
            name = name[: 255 - len(ext) - 1] + "." + ext
        else:
            name = name[:255]

    return name if name else "unnamed_file"


# ─────────────────────────────── user / identity ───────────────────────────────


async def get_or_create_user(
    telegram_id: int,
    username: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
) -> User:
    """Get or create a platform User (see :func:`resolve_user` for the first-contact flag).

    Kept as the plain-``User`` entry point because ~11 call sites want exactly that; only onboarding needs
    to know whether this was a first contact, and churning every caller for one consumer's flag is a poor
    trade. ADR-022 requires the segment SIGNAL to live here rather than in ``funnel.py``, which it does.
    """
    user, _ = await resolve_user(telegram_id, username, first_name, last_name)
    return user


# How stale ``last_active`` may get before a returning user's row is touched again. Without this the column
# only ever held ``created_at`` (nothing but ``set_user_language`` wrote it), so the admin panel's "active 24h"
# counted NEW users, not active ones — ADR-023 #20 asks for real figures on the first screen, and a metric that
# silently means something else is worse than no metric. Throttled because the File Manager calls this per
# operation: exact to within 5 minutes is far more than the 24h window needs, at a fraction of the writes.
_ACTIVITY_TOUCH_AFTER = timedelta(minutes=5)


async def resolve_user(
    telegram_id: int,
    username: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
) -> tuple[User, bool]:
    """Get or create the platform User, and report whether THIS call created it.

    Returns ``(user, is_new)``. ``is_new`` is the onboarding segment signal (ADR-022): first contact gets the
    full introduction, everyone else gets the short one.

    ``is_new`` is derived from the INSERT, never from ``User.last_active``. That stays true even though this
    function now maintains ``last_active`` (below): a timestamp cannot distinguish "first ever contact" from
    "first contact today", and the INSERT can.

    The IntegrityError branch reports ``is_new=False``: losing the insert race means somebody else created
    the row, so this call did not.

    Core mirror is non-breaking (Strangler phase-1b): if the core store is unavailable the bot continues.
    """
    async with async_session() as db:
        result = await db.execute(select(User).where(User.telegram_id == telegram_id))
        user = result.scalar_one_or_none()
        is_new = False

        if user is None:
            try:
                # Check-then-INSERT race: two near-simultaneous /start updates (deep-link + button) or the
                # platform+core double-write can both miss the SELECT above and race a duplicate
                # `telegram_id` INSERT. A SAVEPOINT isolates the INSERT so the loser's IntegrityError unwinds
                # ONLY this row — a bare failed flush would poison the async session (next op ->
                # PendingRollbackError). On collision we re-SELECT the winner's row: idempotent, both /start
                # updates succeed, one inserts and the other reads (core_favorites/_mark_sent pattern).
                async with db.begin_nested():
                    user = User(
                        telegram_id=telegram_id,
                        username=username,
                        first_name=first_name,
                        last_name=last_name,
                    )
                    db.add(user)
                    await db.flush()
                await db.commit()
                await db.refresh(user)
                is_new = True  # this call inserted the row — first contact
            except IntegrityError:
                # The SAVEPOINT already rolled back only the failed INSERT; the outer transaction stays
                # usable, so we re-SELECT the winner's row (which is now committed/visible) and reuse it.
                # (Re-SELECT visibility assumes READ COMMITTED — the default for Postgres/SQLite here.)
                result = await db.execute(select(User).where(User.telegram_id == telegram_id))
                user = result.scalar_one_or_none()
                if user is None:  # collision but the row still isn't visible -> a real, non-race failure
                    raise
                # No refresh needed: the platform session is expire_on_commit=False (database.py), so the
                # freshly-SELECTed row's attributes stay live after commit (a refresh would be an extra round-trip).
                await db.commit()
        else:
            # Returning user: keep ``last_active`` honest. ``onupdate=utcnow`` on the column only fires when
            # the row is actually UPDATEd, and the returning path was pure SELECT — so the column never moved
            # off ``created_at``.
            now = utcnow()
            if user.last_active is None or now - user.last_active >= _ACTIVITY_TOUCH_AFTER:
                user.last_active = now
                await db.commit()

        try:
            async with core_async_session() as core_db:
                await upsert_core_user(
                    core_db,
                    telegram_id,
                    first_name=first_name,
                    last_name=last_name,
                    username=username,
                )
                await core_db.commit()
        except Exception:
            logging.getLogger("tezkino.core_mirror").warning(
                "core.users mirror failed for telegram_id=%s", telegram_id, exc_info=True
            )

        return user, is_new


async def resolve_user_locale(telegram_id: int) -> str:
    """Resolve a user's bot UI locale for the locale middleware (ADR-019). Never raises.

    Reads ``User.language``; a missing row, an unset (NULL) language, or a value not in ``SUPPORTED_LOCALES``
    (e.g. a locale whose `.po` was removed) all resolve to the default ``uz``. First contact is therefore always
    uz — there is no auto ``language_code`` detection.
    """
    # Lazy import: bot_common is imported by the tgbot handlers, so importing tgbot.i18n at module top would risk
    # a circular import during package init. SUPPORTED_LOCALES can change on an i18n reload → read it live.
    from .presentation.bot import i18n

    try:
        async with async_session() as db:
            language = (
                await db.execute(select(User.language).where(User.telegram_id == telegram_id))
            ).scalar_one_or_none()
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
    from .presentation.bot import i18n

    if language not in i18n.SUPPORTED_LOCALES:
        raise ValueError(f"unsupported locale: {language!r}")
    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == telegram_id))).scalar_one_or_none()
        if user is None:
            return False
        user.language = language
        await db.commit()
    return True


async def mint_web_login_token(db: AsyncSession, telegram_id: int) -> str:
    """Mint a web/mini-app access token carrying telegram_id's CURRENT auth_version (SEC2).

    Without the version claim, ``get_current_user`` treats the token as ``ver=0`` and rejects it after any
    logout-all. Passing the live version lets bot-minted links behave like every other session token.
    """
    version = await get_auth_version(db, telegram_id)
    return create_access_token(telegram_id, version=version)


async def build_web_auth_url(telegram_id: int) -> str:
    """Mint a token and build the authenticated web/mini-app entry URL (``/auth?token=...``)."""
    async with async_session() as db:
        token = await mint_web_login_token(db, telegram_id)
    encoded_token = quote(token, safe="")
    return f"{settings.web_base_url}/auth?token={encoded_token}"


# ─────────────────────────────── promo (funnel) ───────────────────────────────


@dataclass
class PromoOutcome:
    """Framework-neutral result of redeeming a funnel promo code.

    ``ok`` → access granted (new or idempotent repeat); the caller shows the ack + Mini-App button.
    Otherwise ``message`` is the one-line reason (no button).
    """

    ok: bool
    message: str
    content_id: int | None = None
    # Why it failed. Callers that must tell "this string is not a code at all" (fall through to search —
    # ADR-023 #9/#15) from "this IS a code but it is spent" (say so; searching would hide a real answer)
    # need the distinction, and `ok=False` alone cannot carry it.
    status: PromoStatus | None = None


async def redeem_promo(code: str, user_ref: int) -> PromoOutcome:
    """Redeem a funnel promo code and return a framework-neutral outcome (Reel→promo funnel, ADR-010 §18.1).

    Attribution is the point: ``promo.redeem`` writes the PromoRedemption row exactly once per (code, user)
    and is idempotent on repeat (ALREADY_REDEEMED). Promo lives in the PLATFORM store.
    """
    async with async_session() as db:
        result = await promo_redeem(db, code, user_ref=user_ref)

    if result.ok:
        ack = "✅ Kod qabul qilindi — tomosha uchun ilovani oching"
        content_id = result.promo_code.content_id if result.promo_code is not None else None
        if content_id is not None:
            # DEFERRED (§18.5): film-specific deep-link routing. For now we only surface the film id.
            ack += f"\nFilm: {content_id}"
        return PromoOutcome(ok=True, message=ack, content_id=content_id, status=result.status)

    if result.status == PromoStatus.EXPIRED:
        return PromoOutcome(ok=False, message="Bu kodning muddati o'tgan.", status=result.status)
    if result.status == PromoStatus.EXHAUSTED:
        return PromoOutcome(ok=False, message="Bu kod chegarasi to'lgan.", status=result.status)
    return PromoOutcome(ok=False, message="Bunday kod topilmadi.", status=result.status)  # NOT_FOUND / INACTIVE
