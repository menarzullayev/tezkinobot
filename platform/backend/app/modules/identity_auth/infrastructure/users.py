"""User upsert, activity and locale of the bot (identity_auth infrastructure).

Moved verbatim from app/bot_common.py (0007 item 2). Each function opens its own session, as before; the mirror to the
core database stays best-effort.
"""

import logging
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.modules.identity_auth.infrastructure.core_identity import upsert_core_user
from app.infrastructure.core_store import core_async_session
from app.infrastructure.database import async_session
from app.infrastructure.models import User
from app.shared.time_utils import utcnow

logger = logging.getLogger("tezkino.bot")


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


async def language_of(telegram_id: int) -> str | None:
    """The stored UI language of a user; None for a missing row or an unset language. DB errors propagate."""
    async with async_session() as db:
        language: str | None = (
            await db.execute(select(User.language).where(User.telegram_id == telegram_id))
        ).scalar_one_or_none()
    return language


async def store_language(telegram_id: int, language: str) -> bool:
    """Write a user's UI language. True if a user row was updated; the caller validates the code."""
    async with async_session() as db:
        user = (await db.execute(select(User).where(User.telegram_id == telegram_id))).scalar_one_or_none()
        if user is None:
            return False
        user.language = language
        await db.commit()
    return True
