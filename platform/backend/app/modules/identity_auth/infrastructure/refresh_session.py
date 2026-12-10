"""SEC6: refresh-token rotation + reuse detection.

Refresh JWTs carry ``jti`` + ``fid`` (family). Each successful ``/auth/refresh`` consumes the
presented jti and mints a successor in the same family. Presenting an already-rotated jti means
the token was stolen (or a race): the entire family is revoked and ``auth_version`` is bumped so
access tokens die too.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import BigInteger, DateTime, String, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.modules.identity_auth.infrastructure.auth_session import bump_auth_version
from app.config import get_settings
from app.infrastructure.database import Base
from app.shared.time_utils import utcnow


class RefreshSession(Base):
    """Server-side refresh token ledger (one row per live or retired jti)."""

    __tablename__ = "refresh_sessions"

    jti: Mapped[str] = mapped_column(String(36), primary_key=True)
    family_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    replaced_by_jti: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


def _new_id() -> str:
    return str(uuid.uuid4())


def encode_refresh_jwt(telegram_id: int, *, version: int, jti: str, family_id: str) -> str:
    """Mint a refresh JWT with jti/fid. Import of jwt kept local to avoid cycles with auth.py."""
    import jwt

    settings = get_settings()
    days = int(getattr(settings, "refresh_token_days", 90) or 90)
    expire = utcnow() + timedelta(days=days)
    payload = {
        "sub": str(telegram_id),
        "exp": expire,
        "type": "refresh",
        "ver": version,
        "jti": jti,
        "fid": family_id,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


async def issue_refresh_token(
    db: AsyncSession,
    telegram_id: int,
    *,
    version: int,
    family_id: str | None = None,
) -> str:
    """Create a ledger row + JWT. Caller commits. New family when ``family_id`` is omitted."""
    settings = get_settings()
    days = int(getattr(settings, "refresh_token_days", 90) or 90)
    jti = _new_id()
    fid = family_id or _new_id()
    db.add(
        RefreshSession(
            jti=jti,
            family_id=fid,
            telegram_id=telegram_id,
            expires_at=utcnow() + timedelta(days=days),
        )
    )
    await db.flush()
    return encode_refresh_jwt(telegram_id, version=version, jti=jti, family_id=fid)


async def revoke_refresh_family(db: AsyncSession, family_id: str) -> None:
    now = utcnow()
    await db.execute(
        update(RefreshSession)
        .where(RefreshSession.family_id == family_id, RefreshSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )


async def revoke_all_refresh_for_user(db: AsyncSession, telegram_id: int) -> None:
    now = utcnow()
    await db.execute(
        update(RefreshSession)
        .where(RefreshSession.telegram_id == telegram_id, RefreshSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )


class RefreshReuseDetected(Exception):
    """Presented refresh jti was already rotated — treat as theft."""


class RefreshRejected(Exception):
    """Invalid / expired / revoked refresh (not reuse)."""


async def rotate_refresh_token(
    db: AsyncSession,
    *,
    telegram_id: int,
    token_version: int,
    jti: str | None,
    family_id: str | None,
    current_auth_version: int,
) -> tuple[str, str]:
    """Validate ledger row, rotate, return ``(access_jwt, refresh_jwt)``.

    Raises ``RefreshReuseDetected`` or ``RefreshRejected``. Caller commits on success;
    on reuse the family is already revoked and auth_version bumped (caller must commit).
    """
    from app.modules.identity_auth.infrastructure.tokens import create_access_token

    if (token_version or 0) < current_auth_version:
        raise RefreshRejected("version")

    if not jti or not family_id:
        # Pre-SEC6 tokens: force re-login rather than leave a skeleton key without a ledger.
        raise RefreshRejected("missing_jti")

    row = (await db.execute(select(RefreshSession).where(RefreshSession.jti == jti))).scalar_one_or_none()

    if row is None:
        raise RefreshRejected("unknown_jti")

    if row.telegram_id != telegram_id or row.family_id != family_id:
        raise RefreshRejected("mismatch")

    now = utcnow()
    if row.expires_at < now:
        raise RefreshRejected("expired")

    if row.revoked_at is not None or row.replaced_by_jti is not None:
        # Reuse: revoke family + global logout.
        await revoke_refresh_family(db, row.family_id)
        await bump_auth_version(db, telegram_id)
        raise RefreshReuseDetected()

    new_jti = _new_id()
    settings = get_settings()
    days = int(getattr(settings, "refresh_token_days", 90) or 90)
    successor = RefreshSession(
        jti=new_jti,
        family_id=row.family_id,
        telegram_id=telegram_id,
        expires_at=now + timedelta(days=days),
    )
    db.add(successor)
    row.replaced_by_jti = new_jti
    row.revoked_at = now
    await db.flush()

    access = create_access_token(telegram_id, version=current_auth_version)
    refresh = encode_refresh_jwt(telegram_id, version=current_auth_version, jti=new_jti, family_id=row.family_id)
    return access, refresh
