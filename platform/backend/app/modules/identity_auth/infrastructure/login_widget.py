"""Login widget storage side: single-use replay claim (in-memory for tests, DB in production)."""

import logging
import time
from collections.abc import Mapping
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity_auth.domain.login_widget import _clamp_max_age, verify_login_widget_crypto

logger = logging.getLogger(__name__)


# In-process fallback (unit tests / single-worker). Production path uses DB via claim_replay_async.
_seen: dict[str, float] = {}


_SEEN_MAX = 4096


def _sweep(now: float) -> None:
    if len(_seen) < _SEEN_MAX:
        expired = [h for h, exp in _seen.items() if exp <= now]
    else:
        expired = list(_seen)
        logger.warning("login-widget replay cache hit %d entries; clearing", len(_seen))
    for h in expired:
        _seen.pop(h, None)


def _claim_memory(received_hash: str, max_age_seconds: int) -> bool:
    now_f = time.time()
    _sweep(now_f)
    if received_hash in _seen:
        return False
    _seen[received_hash] = now_f + max_age_seconds
    return True


def verify_login_widget(payload: Mapping[str, Any], bot_token: str, max_age_seconds: int) -> int | None:
    """Sync verifier with in-memory single-use claim (unit tests / single process)."""
    max_age_seconds = _clamp_max_age(max_age_seconds)
    verified = verify_login_widget_crypto(payload, bot_token, max_age_seconds)
    if verified is None:
        return None
    telegram_id, received_hash = verified
    if not _claim_memory(received_hash, max_age_seconds):
        logger.warning("login widget payload replayed for telegram_id=%s", telegram_id)
        return None
    return telegram_id


async def claim_replay_async(db: AsyncSession, received_hash: str, max_age_seconds: int) -> bool:
    """SEC14: durable single-use claim shared across workers (platform DB).

    Returns True if this hash was newly claimed; False if already seen / race lost.
    """
    from datetime import timedelta

    from app.infrastructure.models import LoginWidgetReplay
    from app.shared.time_utils import utcnow

    max_age_seconds = _clamp_max_age(max_age_seconds)
    now = utcnow()
    # Best-effort sweep of expired rows (bounded).
    try:
        await db.execute(delete(LoginWidgetReplay).where(LoginWidgetReplay.expires_at <= now))
    except Exception:
        logger.warning("login widget replay sweep failed", exc_info=True)

    expires_at = now + timedelta(seconds=max_age_seconds)
    # Dialect-portable unique insert: try insert; IntegrityError / rowcount → replay.
    existing = await db.execute(select(LoginWidgetReplay.hash).where(LoginWidgetReplay.hash == received_hash))
    if existing.scalar_one_or_none() is not None:
        return False

    db.add(LoginWidgetReplay(hash=received_hash, expires_at=expires_at))
    try:
        await db.flush()
        await db.commit()
    except IntegrityError:
        await db.rollback()
        return False
    return True


async def verify_login_widget_async(
    payload: Mapping[str, Any],
    bot_token: str,
    max_age_seconds: int,
    db: AsyncSession,
) -> int | None:
    """Production verifier: crypto + DB replay claim (SEC14)."""
    max_age_seconds = _clamp_max_age(max_age_seconds)
    verified = verify_login_widget_crypto(payload, bot_token, max_age_seconds)
    if verified is None:
        return None
    telegram_id, received_hash = verified
    if not await claim_replay_async(db, received_hash, max_age_seconds):
        logger.warning("login widget payload replayed (db) for telegram_id=%s", telegram_id)
        return None
    return telegram_id
