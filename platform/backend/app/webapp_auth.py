"""Telegram Mini-App `initData` verification → a VERIFIED `telegram_id` (ADR-011 §4).

The public ticket endpoint must never trust a client-supplied id. A mini-app posts its `initData` (a signed
query string Telegram itself produced); this module re-derives the signature with the bot token and only
returns the `telegram_id` when the HMAC matches AND the payload is fresh. Any failure → `None` (the gate then
treats the viewer as anonymous → deny for gated content). This function NEVER raises to the caller.

Scheme (official Telegram WebApp initData validation):
    secret_key   = HMAC_SHA256(key=b"WebAppData", msg=bot_token)
    data_check   = "\n".join(f"{k}={v}" for k, v in sorted(pairs if k != "hash"))
    computed     = HMAC_SHA256(key=secret_key, msg=data_check).hexdigest()
    valid        <=> hmac.compare_digest(computed, received_hash)   # constant-time
Docs: https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from datetime import timezone
from typing import Optional
from urllib.parse import parse_qsl

from .time_utils import utcnow

logger = logging.getLogger(__name__)


def _now_epoch() -> int:
    """Current time as a Unix timestamp, derived from the platform naive-UTC clock (`app.time_utils`).

    `auth_date` is seconds since the epoch (UTC). A naive-UTC datetime's `.timestamp()` would wrongly assume
    LOCAL time, so re-attach UTC before converting — keeps the freshness check correct in any server timezone.
    """
    return int(utcnow().replace(tzinfo=timezone.utc).timestamp())


def verify_init_data(init_data: str, bot_token: str, max_age_seconds: int) -> Optional[int]:
    """Verify Telegram Mini-App `initData` and return the verified `telegram_id`, or `None` on any failure.

    Returns `None` (never raises) when: `init_data`/`bot_token` empty, malformed query string, missing/invalid
    `hash`, HMAC mismatch, missing/old `auth_date` (replay), or missing/unparseable `user` payload.
    """
    if not init_data or not bot_token:
        return None
    try:
        return _verify(init_data, bot_token, max_age_seconds)
    except Exception as exc:  # noqa: BLE001 — fail-closed: any error → anonymous (deny gated), never raise
        logger.warning("initData verification error: %s", exc)
        return None


def _verify(init_data: str, bot_token: str, max_age_seconds: int) -> Optional[int]:
    # 1. Parse the query string; values are URL-decoded (the check string is built from decoded values).
    data = dict(parse_qsl(init_data, keep_blank_values=True))

    # 1b. Pull out (and remove) the received hash.
    received_hash = data.pop("hash", None)
    if not received_hash:
        return None

    # 2. data_check_string = remaining pairs sorted by key, "key=value", joined by "\n".
    data_check_string = "\n".join(f"{key}={value}" for key, value in sorted(data.items()))

    # 3-4. secret_key = HMAC_SHA256("WebAppData", bot_token); computed = HMAC_SHA256(secret_key, data_check).
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    computed = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()

    # 5. Constant-time compare — mismatch → None.
    if not hmac.compare_digest(computed, received_hash):
        return None

    # 6. Freshness (replay protection): auth_date must exist and be within max_age_seconds.
    auth_date_raw = data.get("auth_date")
    if not auth_date_raw:
        return None
    auth_date = int(auth_date_raw)  # ValueError caught by verify_init_data → None
    if _now_epoch() - auth_date > max_age_seconds:
        return None

    # 7. Parse the `user` JSON field and return user["id"] as int.
    user_raw = data.get("user")
    if not user_raw:
        return None
    user = json.loads(user_raw)  # JSONDecodeError caught by verify_init_data → None
    return int(user["id"])  # KeyError/TypeError caught by verify_init_data → None
