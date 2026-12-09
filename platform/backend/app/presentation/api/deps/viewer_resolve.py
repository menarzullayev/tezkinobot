"""Verified viewer identity for public cinema ticket mint (ADR-011 §4 + ADR-025 SEC12).

Trusted sources ONLY (never a raw client-supplied telegram_id):

  1. Mini App ``X-Telegram-Init-Data`` (Telegram HMAC)
  2. Browser Login Widget session: ``Authorization: Bearer`` or httpOnly ``tz_web`` cookie (JWT),
     subject to ``auth_version`` (logout-all)

initData wins when both are present so a Mini App session cannot be shadowed by a stale cookie.
"""

from __future__ import annotations

from fastapi import Request
from fastapi.security.utils import get_authorization_scheme_param
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity_auth.infrastructure.tokens import WEB_SESSION_COOKIE, verify_token_payload
from app.modules.identity_auth.infrastructure.auth_session import get_auth_version
from app.config import get_settings
from app.modules.identity_auth.domain.webapp_auth import verify_init_data

settings = get_settings()


async def resolve_verified_telegram_id(
    request: Request | None,
    x_telegram_init_data: str | None,
    db: AsyncSession,
) -> int | None:
    """Return a verified telegram_id, or None (anonymous). Fail-closed on every bad path."""
    # Direct coroutine calls in tests pass FastAPI's `Header(None)` default object — ignore non-str.
    init_data = x_telegram_init_data if isinstance(x_telegram_init_data, str) else None
    if init_data:
        tid = verify_init_data(
            init_data,
            settings.telegram_bot_token,
            settings.webapp_initdata_max_age_seconds,
        )
        if tid is not None:
            return tid

    token = _extract_session_token(request)
    if not token:
        return None

    try:
        payload = verify_token_payload(token, token_type="access")  # noqa: S106
        if not payload or not payload.get("sub"):
            return None
        telegram_id = int(payload["sub"])
        token_version = payload.get("ver")
    except TypeError, ValueError:
        return None

    if telegram_id <= 0:
        return None

    # SEC2: missing `ver` ≡ 0 so pre-versioning tokens stay subject to logout-all.
    if (token_version or 0) < await get_auth_version(db, telegram_id):
        return None
    return telegram_id


def _extract_session_token(request: Request | None) -> str | None:
    if request is None:
        return None
    headers = getattr(request, "headers", None) or {}
    auth = None
    if hasattr(headers, "get"):
        auth = headers.get("Authorization")
    if auth:
        scheme, param = get_authorization_scheme_param(auth)
        if scheme.lower() == "bearer" and param:
            return param
    cookies = getattr(request, "cookies", None) or {}
    if hasattr(cookies, "get"):
        return cookies.get(WEB_SESSION_COOKIE)
    return None
