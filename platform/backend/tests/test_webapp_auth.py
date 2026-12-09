"""Telegram Mini-App `initData` verification (ADR-011 §4 viewer identity).

Crafts initData signed with a KNOWN test bot token (so we can compute a valid hash) and drives the official
Telegram scheme: HMAC(HMAC("WebAppData", bot_token), data_check_string). Covers the whole failure surface —
valid, tampered hash, stale auth_date (replay), missing/garbage input, empty bot token — proving the function
never raises and returns None on any failure (→ anonymous → deny for gated content).
"""

import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

from app.modules.identity_auth.domain.webapp_auth import verify_init_data

BOT_TOKEN = "123456:TEST-BOT-TOKEN-abcDEF"  # test-only, never a real token  # noqa: S105


def _sign(bot_token: str, fields: dict[str, str]) -> str:
    """Build a valid initData query string for `fields` (which must NOT include `hash`)."""
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode({**fields, "hash": digest})


def _fields(user_id: int, auth_date: int | None = None) -> dict[str, str]:
    return {
        "query_id": "AAHdF6IQAAAAAN0XohDhrOrc",
        "auth_date": str(auth_date if auth_date is not None else int(time.time())),
        "user": json.dumps({"id": user_id, "first_name": "Test", "username": "t"}, separators=(",", ":")),
    }


def test_valid_init_data_returns_telegram_id():
    init_data = _sign(BOT_TOKEN, _fields(user_id=424242))
    assert verify_init_data(init_data, BOT_TOKEN, max_age_seconds=86400) == 424242


def test_tampered_hash_returns_none():
    init_data = _sign(BOT_TOKEN, _fields(user_id=1))
    tampered = init_data[:-4] + ("0000" if not init_data.endswith("0000") else "1111")
    assert verify_init_data(tampered, BOT_TOKEN, max_age_seconds=86400) is None


def test_tampered_payload_invalidates_signature():
    # Sign for user 1, then swap the user field: the hash no longer matches the (modified) data_check_string.
    fields = _fields(user_id=1)
    init_data = _sign(BOT_TOKEN, fields)
    forged = init_data.replace(urlencode({"user": fields["user"]}), urlencode({"user": json.dumps({"id": 99999})}))
    assert verify_init_data(forged, BOT_TOKEN, max_age_seconds=86400) is None


def test_stale_auth_date_returns_none():
    init_data = _sign(BOT_TOKEN, _fields(user_id=7, auth_date=int(time.time()) - 4000))
    assert verify_init_data(init_data, BOT_TOKEN, max_age_seconds=3600) is None


def test_fresh_auth_date_within_max_age_ok():
    init_data = _sign(BOT_TOKEN, _fields(user_id=7, auth_date=int(time.time()) - 100))
    assert verify_init_data(init_data, BOT_TOKEN, max_age_seconds=3600) == 7


def test_missing_auth_date_returns_none():
    fields = {"user": json.dumps({"id": 5})}  # no auth_date
    assert verify_init_data(_sign(BOT_TOKEN, fields), BOT_TOKEN, max_age_seconds=86400) is None


def test_missing_hash_returns_none():
    # Well-formed pairs but no `hash` key at all.
    init_data = urlencode({"auth_date": str(int(time.time())), "user": json.dumps({"id": 5})})
    assert verify_init_data(init_data, BOT_TOKEN, max_age_seconds=86400) is None


def test_missing_user_returns_none():
    init_data = _sign(BOT_TOKEN, {"auth_date": str(int(time.time()))})  # valid hash, no user
    assert verify_init_data(init_data, BOT_TOKEN, max_age_seconds=86400) is None


def test_garbage_and_empty_return_none():
    assert verify_init_data("", BOT_TOKEN, max_age_seconds=86400) is None
    assert verify_init_data("not-a-query-string-at-all", BOT_TOKEN, max_age_seconds=86400) is None
    assert verify_init_data("hash=deadbeef&auth_date=notint", BOT_TOKEN, max_age_seconds=86400) is None


def test_empty_bot_token_returns_none():
    # Cannot verify without the bot token → None even for otherwise-valid initData (ADR-011: can't verify → deny).
    init_data = _sign(BOT_TOKEN, _fields(user_id=1))
    assert verify_init_data(init_data, "", max_age_seconds=86400) is None


def test_wrong_bot_token_returns_none():
    init_data = _sign(BOT_TOKEN, _fields(user_id=1))
    assert verify_init_data(init_data, "999999:DIFFERENT-TOKEN", max_age_seconds=86400) is None
