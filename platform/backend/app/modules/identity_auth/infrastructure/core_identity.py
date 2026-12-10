"""H1 / ADR-004: core.users identity seam (non-breaking AccountProjection).

Canonical user identity lives in transport-independent ``core.db.models.User`` (telegram_id PK).
Platform ``users`` keeps a surrogate ``id`` PK so Folder/File/WatchProgress FKs stay intact.

Phase (a) — this module:
  * every platform user path dual-writes / mirrors into core (``upsert_core_user``);
  * reads overlay profile fields from core onto the platform row (``overlay_platform_user_from_core``);
  * boot backfill ensures existing platform rows exist in core (``backfill_platform_users_to_core``).

Phase (b) — storage collapse (single ``users`` table / FK retarget to telegram_id) is a separate
breaking ADR and is intentionally NOT done here.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from core.db.models.user import User as CoreUser
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    from app.infrastructure.models import User

logger = logging.getLogger("tezkino.core_identity")


async def get_core_user(core_db: AsyncSession, telegram_id: int) -> CoreUser | None:
    """Canonical identity from core.users by telegram_id (or None)."""
    result = await core_db.execute(select(CoreUser).where(CoreUser.telegram_id == telegram_id))
    return result.scalar_one_or_none()


async def upsert_core_user(
    core_db: AsyncSession,
    telegram_id: int,
    *,
    first_name: str | None = None,
    last_name: str | None = None,
    username: str | None = None,
) -> CoreUser:
    """core.users'ni telegram_id bo'yicha yaratadi yoki yangilaydi (identity mirror). Commit — chaqiruvchi zimmasida."""
    user = await get_core_user(core_db, telegram_id)
    if user is None:
        user = CoreUser(
            telegram_id=telegram_id,
            first_name=first_name,
            last_name=last_name,
            username=username,
            is_active=True,
        )
        core_db.add(user)
        await core_db.flush()
    else:
        if first_name is not None:
            user.first_name = first_name
        if last_name is not None:
            user.last_name = last_name
        if username is not None:
            user.username = username
    return user


async def overlay_platform_user_from_core(platform_user: User) -> None:
    """Mutate platform User profile fields in-memory from core SoT (best-effort).

    Does not change ``id`` / ``telegram_id``. If core has no row yet, mirrors platform → core.
    Failures are logged and swallowed so auth continues when the core store is down.
    """
    from app.infrastructure.core_store import core_async_session

    try:
        async with core_async_session() as core_db:
            core = await get_core_user(core_db, platform_user.telegram_id)
            if core is None:
                await upsert_core_user(
                    core_db,
                    platform_user.telegram_id,
                    first_name=platform_user.first_name,
                    last_name=platform_user.last_name,
                    username=platform_user.username,
                )
                await core_db.commit()
                return
            # Core wins for identity display fields when set.
            if core.username is not None:
                platform_user.username = core.username
            if core.first_name is not None:
                platform_user.first_name = core.first_name
            if core.last_name is not None:
                platform_user.last_name = core.last_name
    except Exception:
        logger.warning(
            "core identity overlay failed for telegram_id=%s",
            getattr(platform_user, "telegram_id", None),
            exc_info=True,
        )


async def backfill_platform_users_to_core() -> int:
    """Ensure every platform ``users`` row has a core.users mirror. Returns rows touched."""
    from app.infrastructure.core_store import core_async_session
    from app.infrastructure.database import async_session
    from app.infrastructure.models import User as PlatformUser

    async with async_session() as db:
        rows = (await db.execute(select(PlatformUser))).scalars().all()
        snapshot = [(u.telegram_id, u.first_name, u.last_name, u.username) for u in rows]

    if not snapshot:
        return 0

    count = 0
    try:
        async with core_async_session() as core_db:
            for telegram_id, first_name, last_name, username in snapshot:
                await upsert_core_user(
                    core_db,
                    telegram_id,
                    first_name=first_name,
                    last_name=last_name,
                    username=username,
                )
                count += 1
            await core_db.commit()
    except Exception:
        logger.exception("H1 identity backfill failed")
        return 0
    return count
