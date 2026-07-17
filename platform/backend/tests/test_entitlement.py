"""EntitlementService + per-title access gate (ADR-011).

Gate'lar sof (DB'siz), a'zolik tekshiruvi INJECT qilinadi → real Telegram'ga tegmaydi. Qamrov: FreePublic
(anonim OK), ChannelMembership (login/join_channel/fail-closed/unconfigured), Premium/PayPerFilm stub'lari,
EntitlementService dispatch (har policy → mos gate) + noma'lum policy fail-closed, `parse_access_policy`.
Ticket-path integratsiyasi: FREE_PUBLIC → 200 playUrl (mavjud xatti-harakat saqlanadi), CHANNEL_GATED +
viewer yo'q → 403 required_action=login. Route coroutine'i to'g'ridan chaqiriladi (mavjud test uslubi).
"""

import asyncio

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.routers.public_stream as ps
from app.database import Base
from app.entitlement import (
    AccessPolicy,
    ChannelMembershipGate,
    Decision,
    EntitlementContext,
    EntitlementService,
    FreePublicGate,
    Gate,
    PayPerFilmGate,
    PremiumGate,
    RequiredAction,
    ViewerIdentity,
    parse_access_policy,
)
from app.models import PublicTitle


# ----------------------------------------------------------------------------- helpers


def _ctx(policy: AccessPolicy, viewer=None, content_id="film-1") -> EntitlementContext:
    return EntitlementContext(content_id=content_id, access_policy=policy, viewer=viewer)


VIEWER = ViewerIdentity(telegram_id=777)


def _member_checker(result: bool):
    async def _check(channel_id: int, telegram_id: int) -> bool:
        return result

    return _check


def _raising_checker(exc: Exception):
    async def _check(channel_id: int, telegram_id: int) -> bool:
        raise exc

    return _check


# ----------------------------------------------------------------------------- FreePublicGate


def test_free_public_allows_anonymous():
    d = asyncio.run(FreePublicGate().evaluate(_ctx(AccessPolicy.FREE_PUBLIC, viewer=None)))
    assert d.allow is True
    assert d.required_action is None


def test_free_public_allows_with_viewer():
    d = asyncio.run(FreePublicGate().evaluate(_ctx(AccessPolicy.FREE_PUBLIC, viewer=VIEWER)))
    assert d.allow is True


# ----------------------------------------------------------------------------- ChannelMembershipGate


def test_channel_gate_no_viewer_requires_login():
    gate = ChannelMembershipGate(channel_id=-100123, is_member=_member_checker(True))
    d = asyncio.run(gate.evaluate(_ctx(AccessPolicy.CHANNEL_GATED, viewer=None)))
    assert d.allow is False
    assert d.required_action is RequiredAction.LOGIN


def test_channel_gate_member_allows():
    gate = ChannelMembershipGate(channel_id=-100123, is_member=_member_checker(True))
    d = asyncio.run(gate.evaluate(_ctx(AccessPolicy.CHANNEL_GATED, viewer=VIEWER)))
    assert d.allow is True


def test_channel_gate_not_member_requires_join():
    gate = ChannelMembershipGate(channel_id=-100123, is_member=_member_checker(False))
    d = asyncio.run(gate.evaluate(_ctx(AccessPolicy.CHANNEL_GATED, viewer=VIEWER)))
    assert d.allow is False
    assert d.required_action is RequiredAction.JOIN_CHANNEL


def test_channel_gate_checker_raises_fails_closed():
    # Telegram exception (user unknown / client down / any error) → treat as not-a-member, never allow.
    gate = ChannelMembershipGate(channel_id=-100123, is_member=_raising_checker(RuntimeError("tg down")))
    d = asyncio.run(gate.evaluate(_ctx(AccessPolicy.CHANNEL_GATED, viewer=VIEWER)))
    assert d.allow is False
    assert d.required_action is RequiredAction.JOIN_CHANNEL


def test_channel_gate_unconfigured_channel_denies():
    # channel_id 0 (unset) → fail closed even with a viewer; membership checker is never consulted.
    gate = ChannelMembershipGate(channel_id=0, is_member=_member_checker(True))
    d = asyncio.run(gate.evaluate(_ctx(AccessPolicy.CHANNEL_GATED, viewer=VIEWER)))
    assert d.allow is False
    assert d.required_action is RequiredAction.JOIN_CHANNEL


# ----------------------------------------------------------------------------- Premium / PayPerFilm stubs


def test_premium_gate_stub_denies():
    d = asyncio.run(PremiumGate().evaluate(_ctx(AccessPolicy.PREMIUM, viewer=VIEWER)))
    assert d.allow is False
    assert d.required_action is RequiredAction.PREMIUM_REQUIRED


def test_pay_per_film_gate_stub_denies():
    d = asyncio.run(PayPerFilmGate().evaluate(_ctx(AccessPolicy.PAY_PER_FILM, viewer=VIEWER)))
    assert d.allow is False
    assert d.required_action is RequiredAction.PURCHASE_REQUIRED


# ----------------------------------------------------------------------------- EntitlementService dispatch


def test_service_dispatch_routes_each_policy():
    svc = EntitlementService(
        gates={
            AccessPolicy.FREE_PUBLIC: FreePublicGate(),
            AccessPolicy.CHANNEL_GATED: ChannelMembershipGate(channel_id=-100123, is_member=_member_checker(True)),
            AccessPolicy.PREMIUM: PremiumGate(),
            AccessPolicy.PAY_PER_FILM: PayPerFilmGate(),
        }
    )
    assert asyncio.run(svc.evaluate(_ctx(AccessPolicy.FREE_PUBLIC))).allow is True
    assert asyncio.run(svc.evaluate(_ctx(AccessPolicy.CHANNEL_GATED, viewer=VIEWER))).allow is True

    premium = asyncio.run(svc.evaluate(_ctx(AccessPolicy.PREMIUM, viewer=VIEWER)))
    assert premium.required_action is RequiredAction.PREMIUM_REQUIRED
    ppf = asyncio.run(svc.evaluate(_ctx(AccessPolicy.PAY_PER_FILM, viewer=VIEWER)))
    assert ppf.required_action is RequiredAction.PURCHASE_REQUIRED


def test_service_dispatch_uses_the_right_gate_instance():
    # A CHANNEL_GATED context must reach the ChannelMembershipGate, not any other — prove routing by key.
    class _Marker(Gate):
        async def evaluate(self, ctx: EntitlementContext) -> Decision:
            return Decision.denied("marker", RequiredAction.JOIN_CHANNEL)

    svc = EntitlementService(gates={AccessPolicy.CHANNEL_GATED: _Marker()})
    d = asyncio.run(svc.evaluate(_ctx(AccessPolicy.CHANNEL_GATED, viewer=VIEWER)))
    assert d.reason == "marker"


def test_service_unknown_policy_fails_closed():
    # A policy with no registered gate → deny (fail closed), no allow leak.
    svc = EntitlementService(gates={})
    d = asyncio.run(svc.evaluate(_ctx(AccessPolicy.FREE_PUBLIC)))
    assert d.allow is False
    assert d.reason == "unknown_policy"


# ----------------------------------------------------------------------------- parse_access_policy


def test_parse_access_policy_known_values():
    assert parse_access_policy("free_public") is AccessPolicy.FREE_PUBLIC
    assert parse_access_policy("channel_gated") is AccessPolicy.CHANNEL_GATED
    assert parse_access_policy("premium") is AccessPolicy.PREMIUM
    assert parse_access_policy("pay_per_film") is AccessPolicy.PAY_PER_FILM


def test_parse_access_policy_none_or_empty_defaults_free_public():
    assert parse_access_policy(None) is AccessPolicy.FREE_PUBLIC
    assert parse_access_policy("") is AccessPolicy.FREE_PUBLIC


def test_parse_access_policy_unknown_returns_none():
    assert parse_access_policy("nonsense") is None


# ----------------------------------------------------------------------------- ticket-path integration


class _DummyRequest:
    """Minimal Request stand-in. `public_base_url` returns early when `public_stream_base_url` is set,
    so these attrs are only defensive fallbacks and are never read in these tests."""

    headers: dict = {}

    class url:  # noqa: N801 — mimic Starlette Request.url.scheme access
        scheme = "https"


async def _new_db():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _ticket_flow():
    engine, Session = await _new_db()
    async with Session() as db:
        db.add(PublicTitle(tezkino_id="free-1", title="Free One", channel_message_id=10))
        db.add(
            PublicTitle(tezkino_id="gated-1", title="Gated One", channel_message_id=20, access_policy="channel_gated")
        )
        await db.commit()

        # FREE_PUBLIC → allow → 200 with a signed playUrl (existing behavior preserved).
        ok = await ps.create_ticket(ps.TicketRequest(id="free-1"), _DummyRequest(), db)
        assert ok["id"] == "free-1"
        assert ok["title"] == "Free One"
        assert ok["playUrl"].startswith("https://stream.test/v1/play/free-1?exp=")
        assert "sig=" in ok["playUrl"]

        # CHANNEL_GATED + viewer=None (anonymous endpoint has no verified identity) → 403 login.
        with pytest.raises(ps.HTTPException) as ei:
            await ps.create_ticket(ps.TicketRequest(id="gated-1"), _DummyRequest(), db)
        assert ei.value.status_code == 403
        assert ei.value.detail == {"error": "forbidden", "required_action": "login"}
    await engine.dispose()


def test_ticket_path_free_public_allows_gated_denies(monkeypatch):
    monkeypatch.setattr(ps.settings, "stream_signing_secret", "test-secret")
    monkeypatch.setattr(ps.settings, "public_stream_base_url", "https://stream.test")
    asyncio.run(_ticket_flow())


async def _ticket_flow_corrupt_policy():
    """Fail-closed at the door: an unparseable / forward-unknown stored access_policy must 403 and never mint a
    ticket. This is the single most security-sensitive branch — it guards against a route-level coalesce-to-default
    (e.g. ``parse_access_policy(...) or FREE_PUBLIC``) that would fail OPEN, a regression no other test catches
    (the parser's None result is only asserted in isolation, never driven through POST /v1/ticket)."""
    engine, Session = await _new_db()
    async with Session() as db:
        # 'premuim' — an operator typo / a policy string a newer build knows and this one doesn't.
        db.add(PublicTitle(tezkino_id="bad-1", title="Bad One", channel_message_id=30, access_policy="premuim"))
        await db.commit()

        with pytest.raises(ps.HTTPException) as ei:
            await ps.create_ticket(ps.TicketRequest(id="bad-1"), _DummyRequest(), db)
        assert ei.value.status_code == 403
        assert ei.value.detail == {"error": "forbidden", "required_action": None}
    await engine.dispose()


def test_ticket_path_corrupt_policy_fails_closed(monkeypatch):
    monkeypatch.setattr(ps.settings, "stream_signing_secret", "test-secret")
    monkeypatch.setattr(ps.settings, "public_stream_base_url", "https://stream.test")
    asyncio.run(_ticket_flow_corrupt_policy())
