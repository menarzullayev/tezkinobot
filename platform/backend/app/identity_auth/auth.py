"""
JWT authentication utilities.
"""

from datetime import timedelta
from typing import Any, cast

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .auth_session import get_auth_version
from app.config import get_settings
from app.infrastructure.database import get_db
from app.infrastructure.models import User
from app.time_utils import utcnow

settings = get_settings()
security = HTTPBearer(auto_error=False)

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


# The default only satisfies the annotation: FastAPI injects the real Request for this parameter.
_NO_REQUEST: Request = cast(Request, None)


async def get_current_user(
    request: Request = _NO_REQUEST,
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Dependency to get current authenticated user. Supports Bearer token or query param."""
    token = None

    # Try getting token from Authorization header
    if credentials:
        token = credentials.credentials

    # If not in header, try query parameter (for streaming/images)
    if not token and request and "token" in request.query_params:
        token = request.query_params["token"]

    # ADR-025: the browser Login Widget session. Checked LAST so an explicit Authorization header
    # always wins — a stale cookie must never shadow the credential the caller actually sent.
    if not token and request:
        token = request.cookies.get(WEB_SESSION_COOKIE)

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Verify token
    try:
        payload = verify_token_payload(token)
        sub = payload.get("sub") if payload else None
        telegram_id = int(sub) if sub else None
        token_version = payload.get("ver") if payload else None
    except Exception:
        telegram_id = None
        token_version = None

    if not telegram_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    result = await db.execute(select(User).where(User.telegram_id == telegram_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )

    # Check token version for global logout. SEC2: a missing `ver` claim is treated as version 0
    # (fail-safe) so pre-versioning tokens are still subject to logout-all instead of bypassing it.
    if (token_version or 0) < await get_auth_version(db, telegram_id):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been invalidated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # H1: core.users is identity SoT — overlay profile fields onto the platform AccountProjection.
    from app.core_identity import overlay_platform_user_from_core

    await overlay_platform_user_from_core(user)
    return user
