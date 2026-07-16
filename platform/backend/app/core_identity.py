"""Sprint 1.9 #1 (ADR-004 phased, NON-BREAKING): core.users identity seam.

Platform 'references core.users' through this adapter — canonical user identity lives in the
transport-independent core (`core.db.models.User`, keyed by `telegram_id`).

Phase 1 (this): platform MIRRORS identity into core (upsert), establishing core as the identity source of
truth. Platform's own `users` table (surrogate `id` PK) and all its FKs (folders/files → users.id) stay
UNTOUCHED — so API/behavior is preserved and every commit is reversible. Storage unification (a single
`users` table) is a later, explicitly-breaking phase and is intentionally NOT done here.

Core is addressed via its OWN session (`core.db.session`), i.e. a separate store, which avoids the
`users` table-name collision between core and platform in one database.
"""

from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.db.models.user import User as CoreUser


async def get_core_user(core_db: AsyncSession, telegram_id: int) -> Optional[CoreUser]:
    """Canonical identity from core.users by telegram_id (or None)."""
    result = await core_db.execute(
        select(CoreUser).where(CoreUser.telegram_id == telegram_id)
    )
    return result.scalar_one_or_none()


async def upsert_core_user(
    core_db: AsyncSession,
    telegram_id: int,
    *,
    first_name: Optional[str] = None,
    last_name: Optional[str] = None,
    username: Optional[str] = None,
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
