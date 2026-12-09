"""Telegram Login Widget verification (ADR-025).

The widget payload is a weaker artifact than Mini App `initData`: it is a static string the user can
see and copy, so the checks that matter are the ones that stop it being reused. These tests pin the
three ADR-025 conditions the verifier owns — a separate scheme with no fallback, a short freshness
window, and single use — plus the ordinary signature checks.
"""

from typing import Any
import hashlib
import hmac
import time

import pytest

from app.modules.identity_auth.infrastructure import login_widget as lw
from app.modules.identity_auth.infrastructure.login_widget import verify_login_widget

TOKEN = "123456:test-bot-token-value-for-signing-only"  # noqa: S105
UID = 4242
MAX_AGE = 60


def _sign(payload: dict[str, Any], token: str = TOKEN) -> dict[str, Any]:
    """Build a payload signed the way Telegram signs a login widget: SHA256(token) as the key."""
    fields = {k: v for k, v in payload.items() if k != "hash"}
    data_check = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    secret = hashlib.sha256(token.encode()).digest()
    sig = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    return {**fields, "hash": sig}


def _fresh(**overrides: Any) -> dict[str, Any]:
    base = {"id": UID, "auth_date": int(time.time()), "first_name": "Ali", "username": "ali"}
    base.update(overrides)
    return _sign(base)


@pytest.fixture(autouse=True)
def _clear_replay_cache():
    lw._seen.clear()
    yield
    lw._seen.clear()


def test_valid_payload_returns_telegram_id():
    assert verify_login_widget(_fresh(), TOKEN, MAX_AGE) == UID


def test_tampered_field_is_rejected():
    """Changing any signed field must invalidate the signature — including the id itself."""
    payload = _fresh()
    payload["id"] = UID + 1
    assert verify_login_widget(payload, TOKEN, MAX_AGE) is None


def test_wrong_bot_token_is_rejected():
    assert verify_login_widget(_fresh(), "999:some-other-token", MAX_AGE) is None


def test_miniapp_scheme_signature_is_rejected():
    """The load-bearing separation: a payload signed with the Mini App scheme must NOT verify here.

    Mini App uses HMAC(key=b"WebAppData", msg=token) as the secret; the widget uses SHA256(token).
    If the verifier ever fell back between the two, an attacker would only need to satisfy whichever
    derivation they could reach.
    """
    fields = {"id": UID, "auth_date": int(time.time()), "first_name": "Ali"}
    data_check = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    miniapp_secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    sig = hmac.new(miniapp_secret, data_check.encode(), hashlib.sha256).hexdigest()
    assert verify_login_widget({**fields, "hash": sig}, TOKEN, MAX_AGE) is None


def test_stale_payload_is_rejected():
    stale = _fresh(auth_date=int(time.time()) - (MAX_AGE + 5))
    assert verify_login_widget(stale, TOKEN, MAX_AGE) is None


def test_future_dated_payload_is_rejected():
    """A forged auth_date must not buy extra lifetime by claiming to be from the future."""
    future = _fresh(auth_date=int(time.time()) + 600)
    assert verify_login_widget(future, TOKEN, MAX_AGE) is None


def test_payload_is_single_use():
    """The replay cache is what stops a copied payload being presented twice inside its window."""
    payload = _fresh()
    assert verify_login_widget(payload, TOKEN, MAX_AGE) == UID
    assert verify_login_widget(payload, TOKEN, MAX_AGE) is None


def test_unknown_field_is_rejected_not_dropped():
    """Silently dropping unknown fields would let a captured signature validate a changed payload."""
    payload = _fresh()
    payload["is_admin"] = "1"
    assert verify_login_widget(payload, TOKEN, MAX_AGE) is None


def test_missing_hash_or_empty_inputs_are_rejected():
    payload = _fresh()
    payload.pop("hash")
    assert verify_login_widget(payload, TOKEN, MAX_AGE) is None
    assert verify_login_widget({}, TOKEN, MAX_AGE) is None
    assert verify_login_widget(_fresh(), "", MAX_AGE) is None


def test_malformed_hash_does_not_raise():
    payload = _fresh()
    payload["hash"] = "not-hex-at-all"
    assert verify_login_widget(payload, TOKEN, MAX_AGE) is None


def test_failed_verification_does_not_poison_the_replay_cache():
    """The cache is written only after the HMAC passes, so a forged hash cannot pre-burn a real one."""
    good = _fresh()
    forged = {**good, "hash": "0" * 64}
    assert verify_login_widget(forged, TOKEN, MAX_AGE) is None
    assert verify_login_widget(good, TOKEN, MAX_AGE) == UID


def test_max_age_above_60_is_clamped():
    """SEC15: misconfigured LOGIN_WIDGET_MAX_AGE must not honour windows above 60s."""
    # Payload aged 90s — would pass if max_age=120 were accepted; clamp to 60 → reject.
    stale = _fresh(auth_date=int(time.time()) - 90)
    assert verify_login_widget(stale, TOKEN, 120) is None
    fresh = _fresh()
    assert verify_login_widget(fresh, TOKEN, 120) == UID
