"""POST /v1/admin/register access_policy write path + end-to-end CHANNEL_GATED ticket flow (ADR-011 plumbing).

Build 1: admin can classify a title (access_policy round-trips through register → DB → gate); invalid policy →
400; omitted → column default free_public (zero behavior-change). Build 2: a CHANNEL_GATED title + a VERIFIED
mini-app initData reaches the membership gate — member → 200 playUrl, non-member → 403 join_channel — proving
the viewer-identity plumbing makes the gate enforceable end to end.

Route coroutines are called directly (the established platform test style), with an injected membership checker
so the gate never touches real Telegram.
"""

import asyncio
import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

from typing import Any, cast
from fastapi import HTTPException, Request
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.presentation.api.public_stream as ps
from app.infrastructure.database import Base
from app.modules.access_entitlement.domain.entitlement import AccessPolicy
from app.modules.access_entitlement.application.entitlement import FreePublicGate, MembershipRateLimiter
from app.modules.access_entitlement.application.entitlement import ChannelMembershipGate, EntitlementService
from app.modules.access_entitlement.infrastructure.public_titles import get_public_title

ADMIN_TOKEN = "test-admin-token"  # noqa: S105
BOT_TOKEN = "123456:TEST-BOT-TOKEN-abcDEF"  # noqa: S105
CHANNEL_URL = "https://t.me/tezkino_test"


# ----------------------------------------------------------------------------- helpers


class _DummyRequest:
    """Minimal Request stand-in; `public_base_url` returns early when `public_stream_base_url` is set."""

    headers: dict[str, str] = {}

    class url:
        scheme = "https"


async def _new_db() -> Any:
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def _sign_init_data(bot_token: str, user_id: int, auth_date: int | None = None) -> str:
    fields = {
        "auth_date": str(auth_date if auth_date is not None else int(time.time())),
        "user": json.dumps({"id": user_id, "first_name": "Test"}, separators=(",", ":")),
    }
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode({**fields, "hash": digest})


def _member_checker(result: bool) -> Any:
    async def _check(channel_id: int, telegram_id: int) -> bool:
        return result

    return _check


class _SpyChecker:
    """Membership checker stand-in that counts calls — proves the rate-limit pre-guard skipped get_chat_member."""

    def __init__(self, result: bool) -> None:
        self.result = result
        self.calls = 0

    async def __call__(self, channel_id: int, telegram_id: int) -> bool:
        self.calls += 1
        return self.result


class _Clock:
    """Injectable monotonic clock — advance it explicitly instead of sleeping (deterministic cooldown tests)."""

    def __init__(self, start: float = 1000.0) -> None:
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt


# ----------------------------------------------------------------------------- Build 1: admin write path


async def _admin_flow() -> Any:
    engine, Session = await _new_db()
    async with Session() as db:
        # 1. Register WITH access_policy=channel_gated → stored and normalized.
        res = await ps.admin_register(
            ps.AdminRegisterRequest(id="gated", messageId=10, access_policy="channel_gated"),
            db,
            authorization=f"Bearer {ADMIN_TOKEN}",
        )
        assert res["entry"]["accessPolicy"] == "channel_gated"
        row = await get_public_title(db, "gated")
        assert cast(Any, row).access_policy == "channel_gated"

        # POST /v1/ticket for it (no initData → viewer=None) → 403 gate denies (login).
        with pytest.raises(HTTPException) as ei:
            await ps.create_ticket(ps.TicketRequest(id="gated"), cast(Request, _DummyRequest()), db)
        assert ei.value.status_code == 403
        # `bot_url` is additive on the LOGIN branch and comes from CONFIG. Asserting it is "" encoded "the
        # developer has no .env" — true in CI, false on any working machine, which is why this failed locally
        # while CI stayed green. Compare against the configured value instead.
        assert cast(Any, ei.value).detail["error"] == "forbidden"
        assert cast(Any, ei.value).detail["required_action"] == "login"
        assert cast(Any, ei.value).detail["bot_url"] == ps.settings.bot_url

        # 2. Invalid policy → 400 invalid_access_policy (never silently coalesced to a default).
        with pytest.raises(HTTPException) as ei2:
            await ps.admin_register(
                ps.AdminRegisterRequest(id="bad", messageId=11, access_policy="nonsense"),
                db,
                authorization=f"Bearer {ADMIN_TOKEN}",
            )
        assert ei2.value.status_code == 400
        assert cast(Any, ei2.value).detail == {"error": "invalid_access_policy"}
        assert await get_public_title(db, "bad") is None  # rejected before persist

        # 3. Omitted → column default free_public (zero behavior-change), ticket allowed anonymously.
        res3 = await ps.admin_register(
            ps.AdminRegisterRequest(id="plain", messageId=12),
            db,
            authorization=f"Bearer {ADMIN_TOKEN}",
        )
        assert res3["entry"]["accessPolicy"] == "free_public"
        ok = await ps.create_ticket(ps.TicketRequest(id="plain"), cast(Request, _DummyRequest()), db)
        assert ok["id"] == "plain"
        assert "sig=" in ok["playUrl"]

        # 4. Re-register the gated title WITHOUT the field → stored policy is NOT clobbered.
        await ps.admin_register(
            ps.AdminRegisterRequest(id="gated", messageId=10, title="Renamed"),
            db,
            authorization=f"Bearer {ADMIN_TOKEN}",
        )
        row2 = await get_public_title(db, "gated")
        assert cast(Any, row2).access_policy == "channel_gated"
        assert cast(Any, row2).title == "Renamed"

        # 5. Re-register the gated title with an EMPTY access_policy → 400 (must NOT silently downgrade the gate).
        # "" is not a valid policy; the read-path coalesce ""→FREE_PUBLIC must not leak into the write boundary.
        with pytest.raises(HTTPException) as ei5:
            await ps.admin_register(
                ps.AdminRegisterRequest(id="gated", messageId=10, access_policy=""),
                db,
                authorization=f"Bearer {ADMIN_TOKEN}",
            )
        assert ei5.value.status_code == 400
        assert cast(Any, ei5.value).detail == {"error": "invalid_access_policy"}
        row3 = await get_public_title(db, "gated")
        assert cast(Any, row3).access_policy == "channel_gated"  # unchanged — no silent downgrade
    await engine.dispose()


def test_admin_register_access_policy_write_path(monkeypatch):
    monkeypatch.setattr(ps.settings, "admin_token", ADMIN_TOKEN)
    monkeypatch.setattr(ps.settings, "stream_signing_secret", "test-secret")
    monkeypatch.setattr(ps.settings, "public_stream_base_url", "https://stream.test")
    asyncio.run(_admin_flow())


# ----------------------------------------------------------------------------- Build 2: end-to-end gated flow


async def _e2e_flow(member: bool) -> Any:
    engine, Session = await _new_db()
    async with Session() as db:
        await ps.admin_register(
            ps.AdminRegisterRequest(id="film-x", messageId=99, access_policy="channel_gated"),
            db,
            authorization=f"Bearer {ADMIN_TOKEN}",
        )
        init_data = _sign_init_data(BOT_TOKEN, user_id=555)
        result = await ps.create_ticket(
            ps.TicketRequest(id="film-x"), cast(Request, _DummyRequest()), db, x_telegram_init_data=init_data
        )
    await engine.dispose()
    return result


def _install_gate(monkeypatch: pytest.MonkeyPatch, member: bool) -> Any:
    monkeypatch.setattr(ps.settings, "admin_token", ADMIN_TOKEN)
    monkeypatch.setattr(ps.settings, "stream_signing_secret", "test-secret")
    monkeypatch.setattr(ps.settings, "public_stream_base_url", "https://stream.test")
    monkeypatch.setattr(ps.settings, "telegram_bot_token", BOT_TOKEN)
    monkeypatch.setattr(ps.settings, "webapp_initdata_max_age_seconds", 86400)
    monkeypatch.setattr(ps.settings, "entitlement_channel_url", CHANNEL_URL)
    monkeypatch.setattr(
        ps,
        "entitlement_service",
        EntitlementService(
            gates={
                AccessPolicy.FREE_PUBLIC: FreePublicGate(),
                AccessPolicy.CHANNEL_GATED: ChannelMembershipGate(
                    channel_id=-100123, is_member=_member_checker(member)
                ),
            }
        ),
    )


def test_e2e_channel_gated_member_gets_playurl(monkeypatch):
    _install_gate(monkeypatch, member=True)
    result = asyncio.run(_e2e_flow(member=True))
    assert result["id"] == "film-x"
    assert result["playUrl"].startswith("https://stream.test/v1/play/film-x?exp=")
    assert "sig=" in result["playUrl"]


def test_e2e_channel_gated_non_member_403_join(monkeypatch):
    _install_gate(monkeypatch, member=False)
    with pytest.raises(HTTPException) as ei:
        asyncio.run(_e2e_flow(member=False))
    assert ei.value.status_code == 403
    # ADR-016: the JOIN_CHANNEL 403 now carries channel_url so the Mini-App can render a "Join channel" button.
    assert cast(Any, ei.value).detail == {
        "error": "forbidden",
        "required_action": "join_channel",
        "channel_url": CHANNEL_URL,
    }


# ----------------------------------------------------------------------------- ADR-016: verify-spam rate-limit


async def _recheck_flow(clock: _Clock, spy: _SpyChecker) -> Any:
    """One viewer re-fires POST /v1/ticket on a CHANNEL_GATED title. The 2nd rapid hit must be throttled BEFORE
    get_chat_member (spy call count unchanged); after the cooldown elapses the checker is consulted again."""
    engine, Session = await _new_db()
    async with Session() as db:
        await ps.admin_register(
            ps.AdminRegisterRequest(id="film-r", messageId=77, access_policy="channel_gated"),
            db,
            authorization=f"Bearer {ADMIN_TOKEN}",
        )
        init_data = _sign_init_data(BOT_TOKEN, user_id=999)

        # 1st check → real membership consulted → 403 join_channel (non-member) + channel_url.
        with pytest.raises(HTTPException) as ei1:
            await ps.create_ticket(
                ps.TicketRequest(id="film-r"), cast(Request, _DummyRequest()), db, x_telegram_init_data=init_data
            )
        assert ei1.value.status_code == 403
        assert cast(Any, ei1.value).detail["required_action"] == "join_channel"
        assert cast(Any, ei1.value).detail["channel_url"] == CHANNEL_URL
        assert spy.calls == 1

        # 2nd rapid check (same viewer, clock not advanced) → 429 rate_limited; get_chat_member NOT re-called.
        with pytest.raises(HTTPException) as ei2:
            await ps.create_ticket(
                ps.TicketRequest(id="film-r"), cast(Request, _DummyRequest()), db, x_telegram_init_data=init_data
            )
        assert ei2.value.status_code == 429
        assert cast(Any, ei2.value).detail["error"] == "rate_limited"
        assert cast(Any, ei2.value).detail["retry_after"] >= 1
        assert cast(Any, ei2.value).headers["Retry-After"] == str(cast(Any, ei2.value).detail["retry_after"])
        assert spy.calls == 1  # pre-guard short-circuited before the shared-breaker call

        # After the cooldown elapses → proceeds to the real check again (still a non-member → 403).
        clock.advance(6.0)
        with pytest.raises(HTTPException) as ei3:
            await ps.create_ticket(
                ps.TicketRequest(id="film-r"), cast(Request, _DummyRequest()), db, x_telegram_init_data=init_data
            )
        assert ei3.value.status_code == 403
        assert spy.calls == 2
    await engine.dispose()


def test_ticket_recheck_per_user_rate_limited(monkeypatch):
    monkeypatch.setattr(ps.settings, "admin_token", ADMIN_TOKEN)
    monkeypatch.setattr(ps.settings, "stream_signing_secret", "test-secret")
    monkeypatch.setattr(ps.settings, "public_stream_base_url", "https://stream.test")
    monkeypatch.setattr(ps.settings, "telegram_bot_token", BOT_TOKEN)
    monkeypatch.setattr(ps.settings, "webapp_initdata_max_age_seconds", 86400)
    monkeypatch.setattr(ps.settings, "entitlement_channel_url", CHANNEL_URL)

    clock = _Clock()
    spy = _SpyChecker(result=False)  # non-member: each real check would deny join_channel
    monkeypatch.setattr(
        ps,
        "entitlement_service",
        EntitlementService(
            gates={
                AccessPolicy.CHANNEL_GATED: ChannelMembershipGate(
                    channel_id=-100123,
                    is_member=spy,
                    rate_limiter=MembershipRateLimiter(min_interval=6.0, clock=clock),
                ),
            }
        ),
    )
    asyncio.run(_recheck_flow(clock, spy))


# ----------------------------------------------------------------- LOGIN dead end carries the bot deep-link

BOT_URL = "https://t.me/tezkinotopbot"


async def _login_flow_no_initdata() -> Any:
    """A browser visit: no `X-Telegram-Init-Data` header at all → viewer is None."""
    engine, Session = await _new_db()
    try:
        async with Session() as db:
            await ps.admin_register(
                ps.AdminRegisterRequest(id="film-x", messageId=99, access_policy="channel_gated"),
                db,
                authorization=f"Bearer {ADMIN_TOKEN}",
            )
            await ps.create_ticket(
                ps.TicketRequest(id="film-x"), cast(Request, _DummyRequest()), db, x_telegram_init_data=None
            )
    finally:
        await engine.dispose()


def test_login_403_carries_bot_url(monkeypatch):
    """A LOGIN deny in a browser is terminal — `initData` only exists inside the Mini App, so no amount of
    retrying can ever satisfy a viewer-bound gate there. The 403 therefore carries the bot deep-link so the
    SPA can offer a way out instead of a broken player. Matters because the whole catalog is CHANNEL_GATED
    (ADR-021 §18.15), which makes this every browser play attempt."""
    _install_gate(monkeypatch, member=False)
    monkeypatch.setattr(ps.settings, "bot_url", BOT_URL)

    with pytest.raises(HTTPException) as ei:
        asyncio.run(_login_flow_no_initdata())

    assert ei.value.status_code == 403
    assert cast(Any, ei.value).detail == {"error": "forbidden", "required_action": "login", "bot_url": BOT_URL}
    # The channel link belongs to the JOIN_CHANNEL branch only — it must not leak into a LOGIN deny.
    assert "channel_url" not in cast(Any, ei.value).detail


def test_login_403_without_bot_url_stays_valid(monkeypatch):
    """Unset in dev → the field is present but empty; the SPA hides the button rather than crashing."""
    _install_gate(monkeypatch, member=False)
    monkeypatch.setattr(ps.settings, "bot_url", "")
    with pytest.raises(HTTPException) as ei:
        asyncio.run(_login_flow_no_initdata())
    assert cast(Any, ei.value).detail["required_action"] == "login"
    assert cast(Any, ei.value).detail["bot_url"] == ""
