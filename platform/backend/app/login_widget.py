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

  1. A SHORT freshness window (ADR-025 requires <= 60s). Reusing the Mini App's 24h window would turn
     the payload into a copyable day-long account credential.
  2. A single-use replay cache keyed on the signature, so even inside the window a payload cannot be
     presented twice.
  3. A strict field allowlist. Telegram signs whatever it sends; accepting unknown fields into the
     data-check string lets an attacker append or drop fields and still produce a string that
     validates against a signature they captured.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import time
from typing import Any, Mapping, Optional

logger = logging.getLogger(__name__)

# Telegram signs exactly these for the login widget. Anything else in the payload is not ours to
# trust — an unexpected field means either a Telegram change we have not reviewed or tampering.
_SIGNED_FIELDS = frozenset({"auth_date", "first_name", "id", "last_name", "photo_url", "username"})

# ADR-025 condition 3: single-use. Keyed on the hash (unique per payload). Bounded because entries
# live at most `max_age_seconds` (<= 60s by policy) and are swept on every insert.
_seen: dict[str, float] = {}
_SEEN_MAX = 4096


def _sweep(now: float) -> None:
    if len(_seen) < _SEEN_MAX:
        expired = [h for h, exp in _seen.items() if exp <= now]
    else:
        # Pathological growth (burst or a misconfigured huge max_age): drop everything rather than
        # let the map grow without bound. Worst case a payload becomes replayable within its window,
        # which is the pre-ADR-025 behaviour — never worse.
        expired = list(_seen)
        logger.warning("play-widget replay cache hit %d entries; clearing", len(_seen))
    for h in expired:
        _seen.pop(h, None)


def verify_login_widget(payload: Mapping[str, Any], bot_token: str, max_age_seconds: int) -> Optional[int]:
    """Verify a Telegram Login Widget payload and return the verified `telegram_id`, or `None`.

    Returns `None` (never raises) when: payload/token empty, unknown or missing fields, missing or
    malformed `hash`, HMAC mismatch, `auth_date` missing/old/in the future, or the payload was
    already used. Fail-closed on every path — the caller treats `None` as anonymous.
    """
    if not payload or not bot_token:
        return None
    try:
        return _verify(payload, bot_token, max_age_seconds)
    except Exception:  # noqa: BLE001 — fail-closed; a verification bug must never authenticate
        logger.warning("login widget verification raised; treating as anonymous", exc_info=True)
        return None


def _verify(payload: Mapping[str, Any], bot_token: str, max_age_seconds: int) -> Optional[int]:
    received_hash = str(payload.get("hash") or "").strip().lower()
    if not received_hash:
        return None

    fields = {k: v for k, v in payload.items() if k != "hash"}
    # Strict allowlist — reject rather than silently drop, so a field-injection attempt fails loudly
    # instead of validating against a captured signature.
    if not fields or not set(fields).issubset(_SIGNED_FIELDS):
        logger.warning("login widget payload has unexpected fields: %s", sorted(set(fields) - _SIGNED_FIELDS))
        return None

    try:
        auth_date = int(fields["auth_date"])
        telegram_id = int(fields["id"])
    except (KeyError, TypeError, ValueError):
        return None
    if telegram_id <= 0:
        return None

    now = int(time.time())
    # Reject future-dated payloads too: a clock-skewed or forged auth_date must not buy extra life.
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

    # Signature is good — now make it single-use. Checked AFTER the HMAC so an unauthenticated caller
    # cannot poison the cache with guessed hashes.
    now_f = time.time()
    _sweep(now_f)
    if received_hash in _seen:
        logger.warning("login widget payload replayed for telegram_id=%s", telegram_id)
        return None
    _seen[received_hash] = now_f + max_age_seconds

    return telegram_id
