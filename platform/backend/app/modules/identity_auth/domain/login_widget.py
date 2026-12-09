"""Login widget (Telegram Login Widget) pure checks: HMAC, freshness, parsing. No I/O, no storage."""

import hashlib
import hmac
import logging
import time
from collections.abc import Mapping
from typing import Any


logger = logging.getLogger(__name__)


_SIGNED_FIELDS = frozenset({"auth_date", "first_name", "id", "last_name", "photo_url", "username"})


def _clamp_max_age(max_age_seconds: int) -> int:
    """SEC15: never honour a misconfigured window above ADR-025's 60s ceiling."""
    try:
        n = int(max_age_seconds)
    except TypeError, ValueError:
        return 60
    return max(1, min(n, 60))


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
