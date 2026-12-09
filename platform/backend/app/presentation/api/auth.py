"""
Authentication API endpoints.
"""

from datetime import timedelta
from typing import cast

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict
from slowapi import Limiter
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity_auth.infrastructure.tokens import (
    WEB_SESSION_COOKIE,
    create_access_token,
    create_web_session_token,
    verify_token_payload,
)
from app.presentation.api.deps.auth_deps import get_current_user
from app.modules.identity_auth.infrastructure.auth_session import bump_auth_version, get_auth_version
from app.bot_common import get_or_create_user
from app.client_ip import client_ip_key
from app.config import get_settings
from app.infrastructure.database import get_db
from app.dml_rowcount import dml_rowcount
from app.modules.identity_auth.infrastructure.login_widget import verify_login_widget_async
from app.infrastructure.models import LoginCode, User
from app.modules.identity_auth.infrastructure.refresh_session import (
    RefreshRejected,
    RefreshReuseDetected,
    issue_refresh_token,
    revoke_all_refresh_for_user,
    rotate_refresh_token,
)
from app.schemas import (
    AuthResponse,
    BotInfoResponse,
    LoginCodeResponse,
    RefreshTokenRequest,
    Token,
    UserResponse,
    VerifyCodeRequest,
)
from app.infrastructure.telegram import tg_client
from app.time_utils import utcnow

settings = get_settings()

# Shared key_func with main.app.state.limiter (SEC4). Decorators still need a Limiter instance;
# FastAPI SlowAPI middleware uses app.state.limiter for the actual counters when configured.
limiter = Limiter(key_func=client_ip_key)

router = APIRouter(prefix="/auth", tags=["Authentication"])

# The default only satisfies the annotation: FastAPI injects the real Response for these parameters.
_NO_RESPONSE: Response = cast(Response, None)


@router.get("/bot/info", response_model=BotInfoResponse)
async def get_bot_info_endpoint() -> BotInfoResponse:
    """Get bot username and name for the login screen."""
    try:
        me = await tg_client.get_me()
        return BotInfoResponse(
            username=me.username,
            name=f"{me.first_name} {me.last_name or ''}".strip(),
            server_version="1.0.0",
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/refresh", response_model=Token)
async def refresh_token(
    request: RefreshTokenRequest,
    db: AsyncSession = Depends(get_db),
) -> Token:
    """Refresh access token using refresh token (SEC6: rotate + reuse detection)."""
    payload = verify_token_payload(request.refresh_token, token_type="refresh")  # noqa: S106
    sub = payload.get("sub") if payload else None
    telegram_id = int(sub) if sub else None
    token_version = payload.get("ver") if payload else None
    jti = payload.get("jti") if payload else None
    family_id = payload.get("fid") if payload else None

    if not telegram_id:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    # Verify user exists
    result = await db.execute(select(User).where(User.telegram_id == telegram_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=401, detail="User not found")

    current_version = await get_auth_version(db, telegram_id)
    try:
        new_access_token, new_refresh_token = await rotate_refresh_token(
            db,
            telegram_id=telegram_id,
            token_version=token_version if token_version is not None else 0,
            jti=jti,
            family_id=family_id,
            current_auth_version=current_version,
        )
        await db.commit()
    except RefreshReuseDetected:
        await db.commit()
        raise HTTPException(status_code=401, detail="Refresh token reuse detected")
    except RefreshRejected:
        await db.rollback()
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    return Token(
        access_token=new_access_token,
        refresh_token=new_refresh_token,
    )


@router.post("/logout-all", response_model=None)
async def logout_all(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Invalidate all active sessions for the current user."""
    await bump_auth_version(db, current_user.telegram_id)
    await revoke_all_refresh_for_user(db, current_user.telegram_id)
    await db.commit()
    return {"message": "All sessions have been invalidated"}


@router.get("/me", response_model=UserResponse)
async def get_current_user_info(
    current_user: User = Depends(get_current_user),
) -> UserResponse:
    """Get current authenticated user information."""
    return UserResponse(
        id=current_user.id,
        telegram_id=current_user.telegram_id,
        username=current_user.username,
        first_name=current_user.first_name,
        last_name=current_user.last_name,
        created_at=current_user.created_at,
        last_active=current_user.last_active,
    )


# ── device context for the /login confirmation (ADR-022) ──────────────────────────────────────────────
# `/auth/generate-code` is unauthenticated, so the Telegram-side approver has no other way to tell their own
# TV from an attacker's browser. A coarse label is deliberate: enough to recognise "this is my telly", not a
# fingerprint. Truncated hard — the column is 64 chars and a UA string is attacker-controlled input.
_UA_BROWSERS = (("Edg", "Edge"), ("OPR", "Opera"), ("Chrome", "Chrome"), ("Safari", "Safari"), ("Firefox", "Firefox"))
_UA_PLATFORMS = (
    ("Android", "Android"),
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("Windows", "Windows"),
    ("Mac OS", "macOS"),
    ("Macintosh", "macOS"),
    ("Linux", "Linux"),
    ("SmartTV", "Smart TV"),
    ("Tizen", "Samsung TV"),
)


def describe_device(user_agent: str | None) -> str | None:
    """Coarse "Browser · Platform" label from a User-Agent, or None when it tells us nothing."""
    if not user_agent:
        return None
    browser = next((name for token, name in _UA_BROWSERS if token in user_agent), None)
    platform = next((name for token, name in _UA_PLATFORMS if token in user_agent), None)
    label = " · ".join(p for p in (browser, platform) if p)
    return label[:64] or None


def client_ip(request: Request) -> str | None:
    """Caller IP, honouring the tunnel/proxy header. Only the FIRST hop is trusted-ish and it is display-only."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:45] or None
    return request.client.host[:45] if request.client else None


@router.post("/generate-code", response_model=LoginCodeResponse)
@limiter.limit("30/minute")  # SEC7: unauthenticated endpoint — rate-limit to bound abuse/row-growth
async def generate_login_code(
    request: Request,  # required by the rate limiter
    db: AsyncSession = Depends(get_db),
) -> LoginCodeResponse:
    """
    Generate a new login code for TV/Device authentication.
    The code is displayed to the user and entered in the Telegram bot.
    """
    import secrets
    import string

    alphabet = string.ascii_uppercase + string.digits
    expires_at = utcnow() + timedelta(minutes=5)

    # SEC7: retry on the rare unique-code collision instead of surfacing an IntegrityError as a 500.
    for _ in range(5):
        code = "".join(secrets.choice(alphabet) for _ in range(8))
        # SEC3: store the same IP key verify-code will check (client_ip_key), not the display-only
        # first-XFF hop used in Telegram confirmation copy.
        try:
            mint_ip = client_ip_key(request)
        except Exception:
            mint_ip = None
        if mint_ip == "unknown":
            mint_ip = None
        login_code = LoginCode(
            code=code,
            telegram_id=None,
            expires_at=expires_at,
            request_ip=mint_ip or client_ip(request),
            device_label=describe_device(request.headers.get("user-agent")),
        )
        db.add(login_code)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            continue
        await db.refresh(login_code)
        return LoginCodeResponse(code=code, expires_at=expires_at)

    raise HTTPException(status_code=503, detail="Could not allocate a login code, please retry")


async def _register_login_code_failure(db: AsyncSession, login_code: LoginCode) -> None:
    """SEC3: bump per-code failures and lock after threshold."""
    login_code.failed_attempts = int(login_code.failed_attempts or 0) + 1
    max_fail = int(settings.login_code_max_failures)
    if login_code.failed_attempts >= max_fail:
        login_code.locked_until = utcnow() + timedelta(minutes=int(settings.login_code_lockout_minutes))
    db.add(login_code)
    await db.commit()


@router.post("/verify-code", response_model=AuthResponse)
@limiter.limit("40/minute")  # Allow TV polling while limiting brute force attempts
async def verify_login_code(
    request: Request,  # Required for rate limiter
    code_request: VerifyCodeRequest,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    """
    Check if the login code has been claimed by a user via Telegram bot.
    If claimed, returns access tokens and user info.
    """
    code = code_request.code.upper()
    now = utcnow()

    # Classify the code first (invalid / expired / not-yet-claimed) so error shapes and the TV-polling
    # semantics (an unclaimed code must survive repeated polls) are preserved. The actual consume below
    # is what's made atomic — this SELECT is only for classification, never trusted to gate the mint.
    result = await db.execute(select(LoginCode).where(LoginCode.code == code))
    login_code = result.scalar_one_or_none()

    if not login_code:
        raise HTTPException(status_code=400, detail="Invalid login code")

    # SEC3: per-code lockout (after wrong-IP / abuse). Opaque 429 — do not confirm the code exists
    # beyond the fact the caller already knew the code string.
    if login_code.locked_until is not None and login_code.locked_until > now:
        raise HTTPException(status_code=429, detail="Login code temporarily locked")

    if login_code.expires_at < now:
        await db.execute(delete(LoginCode).where(LoginCode.code == code))
        await db.commit()
        raise HTTPException(status_code=400, detail="Login code expired")

    # Check if user has claimed it (telegram_id is set)
    if not login_code.telegram_id:
        raise HTTPException(status_code=400, detail="Code not yet verified")

    # SEC3: bind consume to the IP that generated the code (TV polls from the same client).
    # Skip when mint had no IP, bind is disabled, or the request has no client (unit tests).
    if settings.login_code_bind_ip and login_code.request_ip and request is not None:
        try:
            verify_ip = client_ip_key(request)
        except Exception:
            verify_ip = "unknown"
        if verify_ip and verify_ip != "unknown" and verify_ip != login_code.request_ip:
            await _register_login_code_failure(db, login_code)
            raise HTTPException(status_code=400, detail="Invalid login code")

    # Get user
    result = await db.execute(select(User).where(User.telegram_id == login_code.telegram_id))
    user = result.scalar_one_or_none()

    if not user or user.telegram_id is None:
        # Should not happen if bot flow is correct
        raise HTTPException(status_code=404, detail="User not found")

    # SEC9: atomically claim (consume) the code so exactly one concurrent verify can win. A single
    # DELETE ... WHERE targeting the unique `code` is atomic per-statement on both SQLite (writes are
    # serialized) and Postgres (row-level write lock; the loser re-evaluates and matches nothing). The
    # winner sees rowcount==1 and proceeds to mint; a racing loser sees rowcount==0 and gets the normal
    # used/invalid-code error instead of a second token set. This replaces the old check-then-delete.
    # Refresh ledger row is created in the same transaction so a crash cannot leave a consumed code
    # without a usable refresh session.
    claim = await db.execute(
        delete(LoginCode).where(
            LoginCode.code == code,
            LoginCode.telegram_id.is_not(None),
            LoginCode.expires_at >= now,
        )
    )

    if dml_rowcount(claim) != 1:
        await db.rollback()
        # A concurrent verify already consumed this code -> behave exactly like an invalid/used code.
        raise HTTPException(status_code=400, detail="Invalid login code")

    # Generate tokens (only after we exclusively own the consume) — SEC6 ledger mint.
    current_version = await get_auth_version(db, user.telegram_id)
    access_token = create_access_token(user.telegram_id, version=current_version)
    refresh_token = await issue_refresh_token(db, user.telegram_id, version=current_version)
    await db.commit()

    return AuthResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=UserResponse.model_validate(user, from_attributes=True),
    )


class TelegramWidgetRequest(BaseModel):
    """Raw Telegram Login Widget payload. Extra fields are REJECTED, not ignored — the verifier
    signs over an exact allowlist, so an unexpected field means tampering or an unreviewed Telegram
    change, and silently dropping it would let a captured signature validate a different payload."""

    model_config = ConfigDict(extra="forbid")

    id: int
    auth_date: int
    hash: str
    first_name: str | None = None
    last_name: str | None = None
    username: str | None = None
    photo_url: str | None = None


@router.post("/telegram-widget", response_model=UserResponse)
@limiter.limit("20/minute")  # unauthenticated endpoint — bound forge attempts and row-growth
async def login_via_telegram_widget(
    request: Request,  # required by the rate limiter
    body: TelegramWidgetRequest,
    db: AsyncSession = Depends(get_db),
    response: Response = _NO_RESPONSE,
) -> UserResponse:
    """Exchange a Telegram Login Widget payload for a browser session (ADR-025).

    The session is returned ONLY as an httpOnly cookie — never in the body. A widget payload is a
    static string the user can see and copy, so it is spent immediately for a server-side session and
    is never handed to page JavaScript. There is deliberately no refresh token on this path.
    """
    telegram_id = await verify_login_widget_async(
        body.model_dump(exclude_none=True),
        settings.telegram_bot_token,
        settings.login_widget_max_age_seconds,
        db,
    )
    if telegram_id is None:
        # One opaque error for every failure mode (bad signature, stale, replayed, unknown field) so
        # the endpoint is not an oracle for which part of a forged payload was wrong.
        raise HTTPException(status_code=401, detail="Invalid Telegram login")

    user = await get_or_create_user(
        telegram_id,
        username=body.username,
        first_name=body.first_name,
        last_name=body.last_name,
    )
    version = await get_auth_version(db, telegram_id)
    if response is not None:
        response.set_cookie(
            key=WEB_SESSION_COOKIE,
            value=create_web_session_token(telegram_id, version=version),
            max_age=settings.web_session_expiry_minutes * 60,
            httponly=True,
            secure=True,
            samesite="lax",
            domain=settings.web_session_cookie_domain or None,
            path="/",
        )
    return UserResponse.model_validate(user, from_attributes=True)


@router.post("/web-logout", status_code=204, response_model=None)
async def web_logout(response: Response = _NO_RESPONSE) -> Response:
    """Clear the browser session cookie. Does not bump auth_version — that is `logout-all`, which
    would also sign the user out of the bot and every other device."""
    if response is not None:
        response.delete_cookie(
            key=WEB_SESSION_COOKIE,
            domain=settings.web_session_cookie_domain or None,
            path="/",
        )
    return Response(status_code=204)
