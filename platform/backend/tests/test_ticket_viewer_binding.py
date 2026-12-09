"""ADR-018 §a viewer-bound ticket + §a′ proxy-source VETO (payments security prerequisite).

Three security levers, all fail-closed:

  1. VARIANT SCHEME (`hmac_sign`): FREE_PUBLIC keeps the LEGACY `id:exp` payload byte-identical to the external
     `stream-proxy/src/sign.js` signer (two-way door); gated/paid use the VIEWER-BOUND `id:exp:tid` payload.
     Presence of `tid` selects the variant — a stripped/tampered tid cannot downgrade to the legacy form.

  2. MINT-BINDING (`POST /v1/ticket`): a FREE_PUBLIC ticket is anonymous + transferable (unchanged); a gated
     ticket is bound to the VERIFIED telegram_id (tid on the URL) and `verify_play` rejects a tid mismatch.

  3. PROXY-SOURCE VETO (`POST /v1/admin/register` + `GET /v1/play`): paid content (PREMIUM/PAY_PER_FILM) may
     never be backed by a `proxy` source — rejected at the register boundary and fail-closed at play time.

Route coroutines are called directly (the established platform test style).
"""

import asyncio
import hashlib
import hmac
import json
import time
from urllib.parse import parse_qs, urlparse

from typing import Any, cast
from fastapi import HTTPException, Request
import pytest
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.presentation.api.public_stream as ps
from app.infrastructure.database import Base
from app.modules.identity_auth.domain.hmac_sign import PLAY_PROOF_COOKIE
from app.modules.access_entitlement.domain.entitlement import AccessPolicy
from app.modules.access_entitlement.application.entitlement import FreePublicGate
from app.modules.access_entitlement.application.entitlement import ChannelMembershipGate, EntitlementService
from app.modules.identity_auth.domain.hmac_sign import sign_play, sign_play_proof, verify_play
from app.infrastructure.models import PublicTitle
from app.modules.access_entitlement.infrastructure.public_titles import get_public_title, get_public_title_for_admin

ADMIN_TOKEN = "test-admin-token"  # noqa: S105
BOT_TOKEN = "123456:TEST-BOT-TOKEN-abcDEF"  # noqa: S105
SECRET = "test-secret"  # noqa: S105
UID = 555


# ----------------------------------------------------------------------------- helpers


class _DummyRequest:
    headers: dict[str, str] = {}

    def __init__(self, cookies: dict[str, str] | None = None):
        # ADR-025: /v1/play reads the play-proof cookie off the request, so the dummy must carry one.
        self.cookies = cookies or {}

    class url:
        scheme = "https"


async def _new_db() -> Any:
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def _sign_init_data(bot_token: str, user_id: int) -> str:
    from urllib.parse import urlencode

    fields = {
        "auth_date": str(int(time.time())),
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


def _params(play_url: str) -> dict[str, Any]:
    q = parse_qs(urlparse(play_url).query)
    return {k: v[0] for k, v in q.items()}


def _configure(monkeypatch: pytest.MonkeyPatch, member: bool = True) -> Any:
    monkeypatch.setattr(ps.settings, "admin_token", ADMIN_TOKEN)
    monkeypatch.setattr(ps.settings, "stream_signing_secret", SECRET)
    monkeypatch.setattr(ps.settings, "public_stream_base_url", "https://stream.test")
    monkeypatch.setattr(ps.settings, "telegram_bot_token", BOT_TOKEN)
    monkeypatch.setattr(ps.settings, "webapp_initdata_max_age_seconds", 86400)
    monkeypatch.setattr(ps.settings, "ticket_ttl_sec", 900)
    monkeypatch.setattr(ps.settings, "bound_ticket_ttl_max_sec", 3600)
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


# ----------------------------------------------------------------------------- 1. variant scheme (pure unit)


def test_free_public_variant_is_external_signer_byte_identical():
    """The legacy (tid=None) payload MUST equal the external stream-proxy/src/sign.js `${id}:${exp}` HMAC."""
    exp = str(int(time.time()) + 900)
    legacy = sign_play(SECRET, "film", exp)
    expected = hmac.new(SECRET.encode(), f"film:{exp}".encode(), hashlib.sha256).hexdigest()
    assert legacy == expected
    assert verify_play(SECRET, "film", exp, legacy) is True
    # A legacy ticket must NOT verify as a bound one, and vice-versa (no cross-variant acceptance).
    assert verify_play(SECRET, "film", exp, legacy, tid="123") is False


def test_bound_variant_binds_tid_and_rejects_mismatch():
    exp = str(int(time.time()) + 900)
    bound = sign_play(SECRET, "film", exp, tid=UID)
    assert bound != sign_play(SECRET, "film", exp)  # binding changes the signature
    assert verify_play(SECRET, "film", exp, bound, tid=UID) is True
    assert verify_play(SECRET, "film", exp, bound, tid=UID + 1) is False  # wrong viewer
    assert verify_play(SECRET, "film", exp, bound) is False  # stripped tid → cannot downgrade
    assert verify_play(SECRET, "film", exp, bound, tid="") is False  # blank tid → fail-closed


def test_expired_and_malformed_fail_closed():
    past = str(int(time.time()) - 1)
    assert verify_play(SECRET, "film", past, sign_play(SECRET, "film", past, tid=UID), tid=UID) is False
    assert verify_play(SECRET, "film", "notint", "deadbeef", tid=UID) is False
    assert verify_play(SECRET, "film", None, None, tid=UID) is False


# ----------------------------------------------------------------------------- 2. mint-binding via /v1/ticket


async def _mint_free() -> Any:
    engine, Session = await _new_db()
    async with Session() as db:
        await ps.admin_register(
            ps.AdminRegisterRequest(id="free-film", messageId=1),
            db,
            authorization=f"Bearer {ADMIN_TOKEN}",
        )
        res = await ps.create_ticket(ps.TicketRequest(id="free-film"), cast(Request, _DummyRequest()), db)
    await engine.dispose()
    return res


def test_free_public_ticket_is_legacy_and_unbound(monkeypatch):
    _configure(monkeypatch)
    res = asyncio.run(_mint_free())
    p = _params(res["playUrl"])
    assert "tid" not in p  # anonymous, transferable, no viewer binding
    # sig is byte-identical to the external legacy signer and verifies as legacy.
    assert p["sig"] == sign_play(SECRET, "free-film", p["exp"])
    assert verify_play(SECRET, "free-film", p["exp"], p["sig"]) is True
    # Appending a tid must NOT let it verify as bound (no accidental cross-variant path).
    assert verify_play(SECRET, "free-film", p["exp"], p["sig"], tid="1") is False


async def _mint_gated() -> Any:
    engine, Session = await _new_db()
    async with Session() as db:
        await ps.admin_register(
            ps.AdminRegisterRequest(id="gated-film", messageId=2, access_policy="channel_gated"),
            db,
            authorization=f"Bearer {ADMIN_TOKEN}",
        )
        res = await ps.create_ticket(
            ps.TicketRequest(id="gated-film"),
            cast(Request, _DummyRequest()),
            db,
            x_telegram_init_data=_sign_init_data(BOT_TOKEN, UID),
        )
    await engine.dispose()
    return res


def test_gated_ticket_is_viewer_bound(monkeypatch):
    _configure(monkeypatch, member=True)
    res = asyncio.run(_mint_gated())
    p = _params(res["playUrl"])
    assert p["tid"] == str(UID)  # bound to the verified telegram_id
    assert verify_play(SECRET, "gated-film", p["exp"], p["sig"], tid=UID) is True
    assert verify_play(SECRET, "gated-film", p["exp"], p["sig"], tid=UID + 1) is False  # not transferable
    assert verify_play(SECRET, "gated-film", p["exp"], p["sig"]) is False  # legacy verify rejects it
    # Bound TTL is capped: exp - now <= min(ticket_ttl, bound_cap) = 900.
    assert int(p["exp"]) - int(time.time()) <= 900


# ----------------------------------------------------------------------------- 3. bound re-verify at /v1/play


async def _play_bound_flow() -> Any:
    engine, Session = await _new_db()
    async with Session() as db:
        url = "https://cdn.asilmedia.example/gated.mp4"
        # CHANNEL_GATED is a FREE-tier gate → a proxy source is permitted (VETO is paid-only).
        db.add(
            PublicTitle(
                tezkino_id="g-proxy",
                access_policy="channel_gated",
                source_type="proxy",
                stream_url=url,
            )
        )
        await db.commit()

        exp = str(int(time.time()) + 900)
        sig = sign_play(SECRET, "g-proxy", exp, tid=UID)
        # ADR-025: a bound ticket only plays when the play-proof cookie accompanies it.
        proof = {PLAY_PROOF_COOKIE: sign_play_proof(SECRET, UID, exp)}

        # correct viewer tid + matching proof → passes the bound verify + VETO allows (free-tier) → 302.
        resp = await ps.play_title(
            "g-proxy", cast(Request, _DummyRequest(proof)), exp=exp, sig=sig, tid=str(UID), db=db
        )
        assert isinstance(resp, RedirectResponse)
        assert resp.headers["location"] == url

        # wrong tid → 403 (bound HMAC mismatch).
        with pytest.raises(HTTPException) as ei_wrong:
            await ps.play_title(
                "g-proxy", cast(Request, _DummyRequest(proof)), exp=exp, sig=sig, tid=str(UID + 1), db=db
            )
        assert ei_wrong.value.status_code == 403

        # stripped tid (legacy verify) → 403, cannot downgrade a bound ticket.
        with pytest.raises(HTTPException) as ei_strip:
            await ps.play_title("g-proxy", cast(Request, _DummyRequest(proof)), exp=exp, sig=sig, tid=None, db=db)
        assert ei_strip.value.status_code == 403

        # ADR-025 — the copied-URL case: same signed URL, no cookie → 403. This is the whole point of the
        # play-proof pair; without it the URL above works for anyone for its full TTL.
        with pytest.raises(HTTPException) as ei_nocookie:
            await ps.play_title("g-proxy", cast(Request, _DummyRequest()), exp=exp, sig=sig, tid=str(UID), db=db)
        assert ei_nocookie.value.status_code == 403

        # A proof minted for a DIFFERENT viewer must not unlock this ticket either.
        other = {PLAY_PROOF_COOKIE: sign_play_proof(SECRET, UID + 7, exp)}
        with pytest.raises(HTTPException) as ei_other:
            await ps.play_title("g-proxy", cast(Request, _DummyRequest(other)), exp=exp, sig=sig, tid=str(UID), db=db)
        assert ei_other.value.status_code == 403
    await engine.dispose()


def test_play_bound_ticket_reverifies_tid(monkeypatch):
    monkeypatch.setattr(ps.settings, "stream_signing_secret", SECRET)
    asyncio.run(_play_bound_flow())


# ----------------------------------------------------------------------------- 4. VETO at register boundary


async def _register_veto_flow() -> Any:
    engine, Session = await _new_db()
    async with Session() as db:
        # A proxy-sourced title (as a future ingest transformer would create).
        db.add(PublicTitle(tezkino_id="proxy-x", source_type="proxy", stream_url="https://cdn.example/x.mp4"))
        await db.commit()

        # Flipping it to a PAID policy is VETOED → 400 (nothing persisted).
        for paid in ("pay_per_film", "premium"):
            with pytest.raises(HTTPException) as ei:
                await ps.admin_register(
                    ps.AdminRegisterRequest(id="proxy-x", messageId=1, access_policy=paid),
                    db,
                    authorization=f"Bearer {ADMIN_TOKEN}",
                )
            assert ei.value.status_code == 400
            assert cast(Any, ei.value).detail == {"error": "policy_source_incompatible"}
        row = await get_public_title_for_admin(db, "proxy-x")
        assert cast(Any, row).access_policy == "free_public"  # unchanged — veto rejected before persist

        # CHANNEL_GATED on the SAME proxy row is fine (free-tier gate, not paid).
        ok = await ps.admin_register(
            ps.AdminRegisterRequest(id="proxy-x", messageId=1, access_policy="channel_gated"),
            db,
            authorization=f"Bearer {ADMIN_TOKEN}",
        )
        assert ok["entry"]["accessPolicy"] == "channel_gated"

        # A NEW telegram-sourced title CAN be paid (source defaults to telegram → compatible).
        ok2 = await ps.admin_register(
            ps.AdminRegisterRequest(id="tg-paid", messageId=9, access_policy="pay_per_film"),
            db,
            authorization=f"Bearer {ADMIN_TOKEN}",
        )
        assert ok2["entry"]["accessPolicy"] == "pay_per_film"
        assert cast(Any, await get_public_title(db, "tg-paid")).source_type == "telegram"
    await engine.dispose()


def test_register_paid_proxy_veto(monkeypatch):
    monkeypatch.setattr(ps.settings, "admin_token", ADMIN_TOKEN)
    asyncio.run(_register_veto_flow())


# ----------------------------------------------------------------------------- 5. VETO fail-closed at play


async def _play_veto_flow() -> Any:
    engine, Session = await _new_db()
    async with Session() as db:
        url = "https://cdn.asilmedia.example/paid.mp4"
        # An out-of-band mis-set row: PAID policy AND proxy source. Play must DENY, never 302 to the raw URL.
        for pid, policy in (("ppv-proxy", "pay_per_film"), ("prem-proxy", "premium")):
            db.add(PublicTitle(tezkino_id=pid, access_policy=policy, source_type="proxy", stream_url=url))
        await db.commit()

        for pid in ("ppv-proxy", "prem-proxy"):
            exp = str(int(time.time()) + 900)
            sig = sign_play(SECRET, pid, exp, tid=UID)  # a structurally VALID bound ticket
            with pytest.raises(HTTPException) as ei:
                await ps.play_title(pid, cast(Request, _DummyRequest()), exp=exp, sig=sig, tid=str(UID), db=db)
            assert ei.value.status_code == 403  # VETO fail-closed — no RedirectResponse to the public URL
    await engine.dispose()


def test_play_paid_proxy_veto_fail_closed(monkeypatch):
    monkeypatch.setattr(ps.settings, "stream_signing_secret", SECRET)
    asyncio.run(_play_veto_flow())
