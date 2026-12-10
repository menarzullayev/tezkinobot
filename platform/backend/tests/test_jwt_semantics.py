"""JWT token semantics after the python-jose -> PyJWT migration.

Tokens already issued to clients (7-day access, 90-day refresh) were minted by python-jose, so the
verifier must keep accepting that exact wire format, and keep rejecting everything python-jose rejected:
expired, tampered, wrong secret, any algorithm other than HS256 (incl. ``none``), non-string ``sub``.
"""

import base64
import hashlib
import hmac
import json
import time
from calendar import timegm
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import jwt
import pytest

from app.modules.identity_auth.infrastructure.tokens import (
    create_access_token,
    create_refresh_token,
    create_web_session_token,
    settings,
    verify_token,
    verify_token_payload,
)
from app.modules.identity_auth.infrastructure.refresh_session import encode_refresh_jwt
from app.shared.time_utils import utcnow


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _hand_signed(
    claims: dict[str, Any],
    *,
    secret: str | None = None,
    alg_header: str = "HS256",
    digest: Callable[..., Any] = hashlib.sha256,
) -> str:
    """Build a compact JWS byte-for-byte the way python-jose did (compact JSON, no PyJWT involved)."""
    header = {"alg": alg_header, "typ": "JWT"}
    signing_input = (
        _b64(json.dumps(header, separators=(",", ":")).encode())
        + "."
        + _b64(json.dumps(claims, separators=(",", ":")).encode())
    )
    key = (secret if secret is not None else settings.jwt_secret).encode()
    sig = hmac.new(key, signing_input.encode(), digest).digest()
    return signing_input + "." + _b64(sig)


def _claims(**over: Any) -> dict[str, Any]:
    base = {"sub": "424242", "exp": int(time.time()) + 600, "type": "access", "ver": 3}
    base.update(over)
    return base


# ---- tokens minted by the old library keep working ----
def test_legacy_hs256_token_is_accepted():
    token = _hand_signed(_claims())
    payload = verify_token_payload(token, "access")
    assert payload is not None
    assert payload["sub"] == "424242"
    assert payload["ver"] == 3
    assert verify_token(token, "access") == 424242


def test_legacy_refresh_token_with_jti_and_fid_is_accepted():
    token = _hand_signed(_claims(type="refresh", jti="j-1", fid="f-1"))
    payload = verify_token_payload(token, "refresh")
    assert payload is not None
    assert (payload["jti"], payload["fid"]) == ("j-1", "f-1")


# ---- tokens minted now have the same wire format ----
def test_minted_access_token_wire_format():
    token = create_access_token(777, version=2)
    header = jwt.get_unverified_header(token)
    assert header == {"alg": "HS256", "typ": "JWT"}
    claims = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    assert claims["sub"] == "777"  # subject stays a string
    assert claims["type"] == "access"
    assert claims["ver"] == 2
    assert isinstance(claims["exp"], int)
    # naive-UTC datetime in -> same epoch out as the old library produced (utc interpretation, not local)
    expected = timegm((utcnow() + timedelta(minutes=settings.jwt_expiry_minutes)).utctimetuple())
    assert abs(claims["exp"] - expected) <= 5


def test_every_minting_path_roundtrips():
    assert verify_token(create_access_token(1), "access") == 1
    assert verify_token(create_web_session_token(2), "access") == 2
    assert verify_token(create_refresh_token(3), "refresh") == 3
    refresh = encode_refresh_jwt(4, version=1, jti="jti-x", family_id="fam-y")
    payload = verify_token_payload(refresh, "refresh")
    assert payload is not None
    assert (payload["jti"], payload["fid"], payload["ver"]) == ("jti-x", "fam-y", 1)


# ---- negative cases: everything the old library refused is still refused ----
def test_expired_token_rejected():
    assert verify_token_payload(_hand_signed(_claims(exp=int(time.time()) - 5)), "access") is None


def test_wrong_secret_rejected():
    assert verify_token_payload(_hand_signed(_claims(), secret="another-secret-value"), "access") is None  # noqa: S106


def test_tampered_payload_rejected():
    head, _body, sig = _hand_signed(_claims()).split(".")
    forged = _b64(json.dumps(_claims(sub="1"), separators=(",", ":")).encode())
    assert verify_token_payload(f"{head}.{forged}.{sig}", "access") is None


@pytest.mark.parametrize(("alg_header", "digest"), [("HS512", hashlib.sha512), ("HS384", hashlib.sha384)])
def test_other_hmac_algorithms_rejected(alg_header, digest):
    token = _hand_signed(_claims(), alg_header=alg_header, digest=digest)
    assert verify_token_payload(token, "access") is None


def test_alg_none_rejected():
    header = _b64(json.dumps({"alg": "none", "typ": "JWT"}).encode())
    body = _b64(json.dumps(_claims()).encode())
    assert verify_token_payload(f"{header}.{body}.", "access") is None


def test_token_type_mismatch_rejected():
    assert verify_token_payload(_hand_signed(_claims(type="refresh")), "access") is None
    assert verify_token_payload(_hand_signed(_claims(type="access")), "refresh") is None


def test_non_string_subject_rejected():
    # python-jose raised JWTClaimsError("Subject must be a string"); PyJWT raises InvalidSubjectError.
    assert verify_token_payload(_hand_signed(_claims(sub=424242)), "access") is None


@pytest.mark.parametrize("garbage", ["", "x", "a.b", "a.b.c", "....", "Bearer abc"])
def test_garbage_rejected(garbage):
    assert verify_token_payload(garbage, "access") is None
    assert verify_token(garbage, "access") is None
