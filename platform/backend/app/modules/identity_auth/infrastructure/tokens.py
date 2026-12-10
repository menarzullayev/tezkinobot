"""JWT access, web-session and refresh tokens: creation and verification (HS256, settings-based)."""

from datetime import timedelta
from typing import Any

import jwt

from app.config import get_settings
from app.shared.time_utils import utcnow


settings = get_settings()


# ADR-025 browser session cookie. Declared here, not in routers/auth.py, because `get_current_user`
# below reads it and the router already imports this module — the reverse would be circular.
WEB_SESSION_COOKIE = "tz_web"


def create_access_token(telegram_id: int, version: int = 0) -> str:
    """Create a JWT access token."""
    expire = utcnow() + timedelta(minutes=settings.jwt_expiry_minutes)
    payload = {
        "sub": str(telegram_id),  # Subject must be string
        "exp": expire,
        "type": "access",
        "ver": version,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def create_web_session_token(telegram_id: int, version: int = 0) -> str:
    """Short-lived access token for the browser Login Widget session (ADR-025).

    Separate from `create_access_token` on purpose. The widget path deliberately gets NO refresh
    token: a 90-day refresh with no rotation, no jti and no device list is exactly what makes account
    sharing cheap and invisible, and the browser is the surface where a leaked session travels
    easiest. When this expires the user re-taps the widget, which costs one click.
    """
    expire = utcnow() + timedelta(minutes=settings.web_session_expiry_minutes)
    payload = {
        "sub": str(telegram_id),
        "exp": expire,
        "type": "access",
        "ver": version,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def create_refresh_token(
    telegram_id: int,
    version: int = 0,
    *,
    jti: str | None = None,
    family_id: str | None = None,
) -> str:
    """Create a JWT refresh token (longer expiry).

    SEC6: production minting goes through ``refresh_session.issue_refresh_token`` so every JWT
    has a ledger row. This helper still exists for tests that build a raw JWT; without jti/fid
    ``/auth/refresh`` rejects the token.
    """
    expire = utcnow() + timedelta(days=int(getattr(settings, "refresh_token_days", 90) or 90))
    payload = {
        "sub": str(telegram_id),  # Subject must be string
        "exp": expire,
        "type": "refresh",
        "ver": version,
    }
    if jti:
        payload["jti"] = jti
    if family_id:
        payload["fid"] = family_id
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def verify_token_payload(token: str, token_type: str = "access") -> dict[str, Any] | None:  # noqa: S107
    """Verify JWT token and return full payload if valid."""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
        if payload.get("type") != token_type:
            return None
        return payload
    except jwt.PyJWTError, ValueError:
        return None


def verify_token(token: str, token_type: str = "access") -> int | None:  # noqa: S107
    """Verify JWT token and return telegram_id if valid."""
    payload = verify_token_payload(token, token_type)
    if not payload:
        return None

    sub = payload.get("sub")
    try:
        return int(sub) if sub is not None else None
    except TypeError, ValueError:  # a non-numeric subject is a forged or broken token: reject, never raise
        return None
