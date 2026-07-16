"""Admin RBAC — bearer ADMIN_TOKEN (constant-time). Platform-owned; core never sees auth (ADR-001/008).

Fail-closed: if ADMIN_TOKEN is unset, every admin route is denied (403). Matches the constant-time pattern
used by hmac_sign.verify_play / public_stream admin.
"""

import hmac
from typing import Optional

from fastapi import Header, HTTPException, status

from .config import get_settings

settings = get_settings()


def require_admin(authorization: Optional[str] = Header(None)) -> None:
    """FastAPI dependency: require a valid `Authorization: Bearer <ADMIN_TOKEN>`; raise 403 otherwise."""
    token = ""
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:].strip()
    admin_token = settings.admin_token
    if not admin_token or not hmac.compare_digest(token.encode(), admin_token.encode()):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
