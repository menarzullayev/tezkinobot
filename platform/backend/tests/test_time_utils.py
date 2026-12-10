"""Regression guard for the naive-UTC helper + JWT expiry after dropping datetime.utcnow().

`utcnow()` must return a NAIVE datetime (platform DateTime columns + login-code comparisons are naive;
an aware value would raise TypeError against them). JWT `exp` built from a naive datetime must still
encode/decode identically (PyJWT, like python-jose before it, treats naive as UTC) — the round-trip below proves it.
"""

from datetime import UTC, datetime

from app.modules.identity_auth.infrastructure.tokens import create_access_token, verify_token, verify_token_payload
from app.shared.time_utils import utcnow


def test_utcnow_is_naive_and_current():
    t = utcnow()
    assert t.tzinfo is None, "utcnow() must be naive to match naive DateTime columns"
    drift = abs((datetime.now(UTC).replace(tzinfo=None) - t).total_seconds())
    assert drift < 5, f"utcnow() drifted {drift}s from real UTC"


def test_access_token_roundtrip_with_naive_exp():
    token = create_access_token(123456, version=7)
    payload = verify_token_payload(token, "access")
    assert payload is not None
    assert payload["sub"] == "123456"
    assert payload["ver"] == 7
    assert payload["type"] == "access"
    # decodes to the telegram_id, and the wrong token_type is rejected
    assert verify_token(token, "access") == 123456
    assert verify_token_payload(token, "refresh") is None
