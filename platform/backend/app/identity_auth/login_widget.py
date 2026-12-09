"""Telegram Login Widget verification → a VERIFIED `telegram_id` (ADR-025).

This is the BROWSER counterpart to `webapp_auth.verify_init_data`, and it is deliberately a separate
module with a separate scheme. The two must never share a code path:

    Login Widget :  secret_key = SHA256(bot_token)
    Mini App     :  secret_key = HMAC_SHA256(key=b"WebAppData", msg=bot_token)

Trying one scheme and falling back to the other on failure is the classic forge hole — an attacker
only has to satisfy whichever check is weaker. There is no fallback here, in either direction.

Docs: https://core.telegram.org/widgets/login#checking-authorization

Three properties this adds over the Mini App path, because a widget payload is a fundamentally
weaker artifact — it is a static string the user can see and copy, whereas `initData` is regenerated
by Telegram on every launch:

  1. A SHORT freshness window (ADR-025 requires <= 60s; SEC15 hard-caps config).
  2. A single-use replay claim keyed on the signature (SEC14: DB-backed across workers; in-memory
     fallback for unit tests that call the sync helper without a session).
  3. A strict field allowlist.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import time
from collections.abc import Mapping
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

_SIGNED_FIELDS = frozenset({"auth_date", "first_name", "id", "last_name", "photo_url", "username"})

# In-process fallback (unit tests / single-worker). Production path uses DB via claim_replay_async.
_seen: dict[str, float] = {}
_SEEN_MAX = 4096


def _clamp_max_age(max_age_seconds: int) -> int:
    """SEC15: never honour a misconfigured window above ADR-025's 60s ceiling."""
    try:
        n = int(max_age_seconds)
    except TypeError, ValueError:
        return 60
    return max(1, min(n, 60))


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


def verify_login_widget_crypto(
    payload: Mapping[str, Any], bot_token: str, max_age_seconds: int
) -> tuple[int, str] | None:
    """HMAC + freshness only. Returns ``(telegram_id, hash)`` or None. Does NOT claim replay."""
    max_age_seconds = _clamp_max_age(max_age_seconds)
    if not payload or not bot_token:
        return None
    try:
        return _verify_crypto(payload, bot_token, max_age_seconds)
    except Exception:
        logger.warning("login widget crypto raised; treating as anonymous", exc_info=True)
        return None


def _verify_crypto(payload: Mapping[str, Any], bot_token: str, max_age_seconds: int) -> tuple[int, str] | None:
    received_hash = str(payload.get("hash") or "").strip().lower()
    if not received_hash:
        return None

    fields = {k: v for k, v in payload.items() if k != "hash"}
    if not fields or not set(fields).issubset(_SIGNED_FIELDS):
        logger.warning("login widget payload has unexpected fields: %s", sorted(set(fields) - _SIGNED_FIELDS))
        return None

    try:
        auth_date = int(fields["auth_date"])
        telegram_id = int(fields["id"])
    except KeyError, TypeError, ValueError:
        return None
    if telegram_id <= 0:
        return None

    now = int(time.time())
    if auth_date > now + 5 or now - auth_date > max_age_seconds:
        return None

    data_check = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    secret_key = hashlib.sha256(bot_token.encode("utf-8")).digest()
    computed = hmac.new(secret_key, data_check.encode("utf-8"), hashlib.sha256).hexdigest()

    try:
        a = bytes.fromhex(computed)
        b = bytes.fromhex(received_hash)
    except ValueError:
        return None
    if len(a) != len(b) or not hmac.compare_digest(a, b):
        return None

    return telegram_id, received_hash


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
    from app.time_utils import utcnow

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
