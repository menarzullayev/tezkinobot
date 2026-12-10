"""FastAPI dependency: the current user from the bearer token or the web-session cookie."""

from typing import cast

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database import get_db
from app.infrastructure.models import User
from app.modules.identity_auth.infrastructure import accounts
from app.modules.identity_auth.infrastructure.auth_session import get_auth_version
from app.modules.identity_auth.infrastructure.tokens import WEB_SESSION_COOKIE, verify_token_payload


security = HTTPBearer(auto_error=False)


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

    user = await accounts.user_by_telegram_id(db, telegram_id)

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
    from app.modules.identity_auth.infrastructure.core_identity import overlay_platform_user_from_core

    await overlay_platform_user_from_core(user)
    return user
