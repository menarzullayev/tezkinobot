"""EntitlementService + per-title access gate (ADR-011).

Gate'lar sof (DB'siz), a'zolik tekshiruvi INJECT qilinadi → real Telegram'ga tegmaydi. Qamrov: FreePublic
(anonim OK), ChannelMembership (login/join_channel/fail-closed/unconfigured), Premium/PayPerFilm stub'lari,
EntitlementService dispatch (har policy → mos gate) + noma'lum policy fail-closed, `parse_access_policy`.
Ticket-path integratsiyasi: FREE_PUBLIC → 200 playUrl (mavjud xatti-harakat saqlanadi), CHANNEL_GATED +
viewer yo'q → 403 required_action=login. Route coroutine'i to'g'ridan chaqiriladi (mavjud test uslubi).
"""

import asyncio
from typing import Any, cast

import pytest
from fastapi import HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.presentation.api.public_stream as ps
from app.infrastructure.database import Base
from app.modules.access_entitlement.domain.entitlement import (
    AccessPolicy,
    Decision,
    EntitlementContext,
    RequiredAction,
    ViewerIdentity,
    parse_access_policy,
)
from app.modules.access_entitlement.application.entitlement import FreePublicGate, Gate, MembershipRateLimiter
from app.modules.access_entitlement.application.entitlement import (
    ChannelMembershipGate,
    EntitlementService,
    PayPerFilmGate,
    PremiumGate,
)
from app.composition.access import default_gates
from app.infrastructure.models import PublicTitle

# ----------------------------------------------------------------------------- helpers


def _ctx(policy: AccessPolicy, viewer: ViewerIdentity | None = None, content_id: str = "film-1") -> EntitlementContext:
    return EntitlementContext(content_id=content_id, access_policy=policy, viewer=viewer)


VIEWER = ViewerIdentity(telegram_id=777)


def _member_checker(result: bool) -> Any:
    async def _check(channel_id: int, telegram_id: int) -> bool:
        return result

    return _check


def _raising_checker(exc: Exception) -> Any:
    async def _check(channel_id: int, telegram_id: int) -> bool:
        raise exc

    return _check


class _SpyChecker:
    """Membership checker that counts calls — lets a test assert get_chat_member was (not) reached."""

    def __init__(self, result: bool) -> None:
        self.result = result
        self.calls = 0

    async def __call__(self, channel_id: int, telegram_id: int) -> bool:
        self.calls += 1
        return self.result


class _Clock:
    """Injectable monotonic clock — advance explicitly instead of sleeping (deterministic cooldown tests)."""

    def __init__(self, start: float = 1000.0) -> None:
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt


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


# ----------------------------------------------------------------------------- MembershipRateLimiter (ADR-016)


def test_rate_limiter_first_check_proceeds():
    rl = MembershipRateLimiter(min_interval=6.0, clock=_Clock())
    assert rl.check(777) is None  # no prior attempt → proceed


def test_rate_limiter_rapid_second_check_throttled():
    clock = _Clock()
    rl = MembershipRateLimiter(min_interval=6.0, clock=clock)
    assert rl.check(777) is None
    wait = rl.check(777)  # same viewer, clock not advanced
    assert wait is not None and wait >= 1  # throttled with a positive wait hint


def test_rate_limiter_after_cooldown_proceeds():
    clock = _Clock()
    rl = MembershipRateLimiter(min_interval=6.0, clock=clock)
    assert rl.check(777) is None
    clock.advance(6.0)  # cooldown elapsed
    assert rl.check(777) is None  # proceeds again


def test_rate_limiter_is_per_user():
    clock = _Clock()
    rl = MembershipRateLimiter(min_interval=6.0, clock=clock)
    assert rl.check(777) is None
    assert rl.check(888) is None  # a different viewer is independent — not throttled by 777's attempt


def test_rate_limiter_map_stays_bounded(monkeypatch):
    """The 'no unbounded memory' invariant (NB1): a flood of distinct ids never grows the map past max_entries."""
    clock = _Clock()
    rl = MembershipRateLimiter(min_interval=6.0, max_entries=100, clock=clock)
    for tid in range(1000):  # 10x the cap of distinct viewers, each advancing time slightly
        clock.advance(0.001)
        rl.check(tid)
    assert len(rl._last) <= 100  # eviction kept the map hard-bounded


def test_rate_limiter_throttle_does_not_extend_window():
    # A throttled attempt must NOT reset the timer — the window is measured from the last PROCEEDED check, so a
    # spammer can't push a legitimate viewer's cooldown out indefinitely.
    clock = _Clock()
    rl = MembershipRateLimiter(min_interval=6.0, clock=clock)
    assert rl.check(777) is None  # proceeds at t=1000
    clock.advance(3.0)
    assert rl.check(777) is not None  # throttled at t=1003
    clock.advance(3.0)
    assert rl.check(777) is None  # t=1006 → 6s since the PROCEEDED check → proceeds (throttle didn't push it out)


# ----------------------------------------------------------------------------- gate + rate limiter integration


def test_channel_gate_throttles_second_check_and_skips_checker():
    clock = _Clock()
    spy = _SpyChecker(result=True)
    gate = ChannelMembershipGate(
        channel_id=-100123, is_member=spy, rate_limiter=MembershipRateLimiter(min_interval=6.0, clock=clock)
    )
    first = asyncio.run(gate.evaluate(_ctx(AccessPolicy.CHANNEL_GATED, viewer=VIEWER)))
    assert first.allow is True
    assert spy.calls == 1

    second = asyncio.run(gate.evaluate(_ctx(AccessPolicy.CHANNEL_GATED, viewer=VIEWER)))
    assert second.allow is False  # throttled → fail-closed, never an allow
    assert second.retry_after is not None and second.retry_after >= 1
    assert second.required_action is None  # a throttle, not a JOIN_CHANNEL deny
    assert spy.calls == 1  # get_chat_member was NOT re-called — the shared breaker is protected


def test_channel_gate_check_after_cooldown_calls_checker_again():
    clock = _Clock()
    spy = _SpyChecker(result=False)
    gate = ChannelMembershipGate(
        channel_id=-100123, is_member=spy, rate_limiter=MembershipRateLimiter(min_interval=6.0, clock=clock)
    )
    asyncio.run(gate.evaluate(_ctx(AccessPolicy.CHANNEL_GATED, viewer=VIEWER)))
    assert spy.calls == 1
    clock.advance(6.0)
    d = asyncio.run(gate.evaluate(_ctx(AccessPolicy.CHANNEL_GATED, viewer=VIEWER)))
    assert d.required_action is RequiredAction.JOIN_CHANNEL  # real check ran again (non-member)
    assert spy.calls == 2


def test_channel_gate_without_limiter_never_throttles():
    # A bare gate (no injected limiter, as the resilience tests build) must re-check every time — the throttle is
    # opt-in so it never interferes with breaker/retry tests that fire the same viewer repeatedly.
    spy = _SpyChecker(result=False)
    gate = ChannelMembershipGate(channel_id=-100123, is_member=spy)
    for _ in range(3):
        asyncio.run(gate.evaluate(_ctx(AccessPolicy.CHANNEL_GATED, viewer=VIEWER)))
    assert spy.calls == 3  # every evaluate reached the checker — no throttling


def test_channel_gate_throttle_never_touches_anonymous():
    # viewer=None → LOGIN deny happens BEFORE the rate-limit pre-guard, so anonymous requests never hit the
    # checker and are never recorded in the limiter (only telegram_id-bearing viewers are tracked).
    clock = _Clock()
    spy = _SpyChecker(result=True)
    rl = MembershipRateLimiter(min_interval=6.0, clock=clock)
    gate = ChannelMembershipGate(channel_id=-100123, is_member=spy, rate_limiter=rl)
    for _ in range(3):
        d = asyncio.run(gate.evaluate(_ctx(AccessPolicy.CHANNEL_GATED, viewer=None)))
        assert d.required_action is RequiredAction.LOGIN
    assert spy.calls == 0
    assert rl.check(VIEWER.telegram_id) is None  # limiter was never populated by the anonymous attempts


# ----------------------------------------------------------------------------- Premium / PayPerFilm stubs


def test_premium_gate_stub_denies():
    d = asyncio.run(PremiumGate().evaluate(_ctx(AccessPolicy.PREMIUM, viewer=VIEWER)))
    assert d.allow is False
    assert d.required_action is RequiredAction.PREMIUM_REQUIRED


def test_pay_per_film_gate_stub_denies():
    d = asyncio.run(PayPerFilmGate().evaluate(_ctx(AccessPolicy.PAY_PER_FILM, viewer=VIEWER)))
    assert d.allow is False
    assert d.required_action is RequiredAction.PURCHASE_REQUIRED


# ----------------------------------------------------------------------------- Premium / PayPerFilm grant wiring (ADR-018)


def _grant_reader(result: bool, calls: list[Any] | None = None) -> Any:
    """A fake grant-reader (mirrors _member_checker). Records (telegram_id, scope, content_ref) if `calls` given."""

    async def _read(telegram_id: int, scope: str, content_ref: str) -> bool:
        if calls is not None:
            calls.append((telegram_id, scope, content_ref))
        return result

    return _read


def _raising_reader(exc: Exception) -> Any:
    async def _read(telegram_id: int, scope: str, content_ref: str) -> bool:
        raise exc

    return _read


def test_paid_gates_no_viewer_require_login():
    # No verified viewer → LOGIN (fail-closed) before any grant read, for BOTH paid gates.
    for gate, policy in (
        (PremiumGate(grant_reader=_grant_reader(True)), AccessPolicy.PREMIUM),
        (PayPerFilmGate(grant_reader=_grant_reader(True)), AccessPolicy.PAY_PER_FILM),
    ):
        d = asyncio.run(gate.evaluate(_ctx(policy, viewer=None)))
        assert d.allow is False
        assert d.required_action is RequiredAction.LOGIN


def test_bare_paid_gates_without_reader_still_deny():
    # Opt-in reader (default None) → the deny-stub is preserved: a bare gate with a viewer denies its own action.
    dp = asyncio.run(PremiumGate().evaluate(_ctx(AccessPolicy.PREMIUM, viewer=VIEWER)))
    assert dp.allow is False and dp.required_action is RequiredAction.PREMIUM_REQUIRED
    df = asyncio.run(PayPerFilmGate().evaluate(_ctx(AccessPolicy.PAY_PER_FILM, viewer=VIEWER)))
    assert df.allow is False and df.required_action is RequiredAction.PURCHASE_REQUIRED


def test_premium_gate_allows_with_active_grant():
    gate = PremiumGate(grant_reader=_grant_reader(True))
    d = asyncio.run(gate.evaluate(_ctx(AccessPolicy.PREMIUM, viewer=VIEWER)))
    assert d.allow is True


def test_premium_gate_denies_without_grant():
    gate = PremiumGate(grant_reader=_grant_reader(False))
    d = asyncio.run(gate.evaluate(_ctx(AccessPolicy.PREMIUM, viewer=VIEWER)))
    assert d.allow is False
    assert d.required_action is RequiredAction.PREMIUM_REQUIRED  # fail-closed on a False grant read


def test_pay_per_film_gate_allows_with_grant_and_passes_scope_and_content():
    calls: list[Any] = []
    gate = PayPerFilmGate(grant_reader=_grant_reader(True, calls))
    d = asyncio.run(gate.evaluate(_ctx(AccessPolicy.PAY_PER_FILM, viewer=VIEWER, content_id="18390")))
    assert d.allow is True
    assert calls == [(VIEWER.telegram_id, "film", "18390")]  # gate passed its scope + the ctx content id


def test_pay_per_film_gate_denies_without_grant():
    gate = PayPerFilmGate(grant_reader=_grant_reader(False))
    d = asyncio.run(gate.evaluate(_ctx(AccessPolicy.PAY_PER_FILM, viewer=VIEWER, content_id="18390")))
    assert d.allow is False
    assert d.required_action is RequiredAction.PURCHASE_REQUIRED


def test_paid_gate_reader_raises_fails_closed():
    # Any grant-read error = no access (never allow on error), mirroring ChannelMembershipGate.
    gate = PayPerFilmGate(grant_reader=_raising_reader(RuntimeError("db down")))
    d = asyncio.run(gate.evaluate(_ctx(AccessPolicy.PAY_PER_FILM, viewer=VIEWER, content_id="1")))
    assert d.allow is False
    assert d.required_action is RequiredAction.PURCHASE_REQUIRED


def test_default_gates_wire_the_grant_read_path():
    # ADR-018: the production paid gates read the live grant ledger (a reader is wired). Safe — no grant exists
    # until apply_paid_transaction (SP4 webhook), so this does not make paid content live.
    gates = default_gates()
    assert getattr(gates[AccessPolicy.PREMIUM], "_grant_reader", None) is not None
    assert getattr(gates[AccessPolicy.PAY_PER_FILM], "_grant_reader", None) is not None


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

    headers: dict[str, str] = {}

    class url:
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
        ok = await ps.create_ticket(ps.TicketRequest(id="free-1"), cast(Request, _DummyRequest()), db)
        assert ok["id"] == "free-1"
        assert ok["title"] == "Free One"
        assert ok["playUrl"].startswith("https://stream.test/v1/play/free-1?exp=")
        assert "sig=" in ok["playUrl"]

        # CHANNEL_GATED + viewer=None (anonymous endpoint has no verified identity) → 403 login.
        with pytest.raises(HTTPException) as ei:
            await ps.create_ticket(ps.TicketRequest(id="gated-1"), cast(Request, _DummyRequest()), db)
        assert ei.value.status_code == 403
        # `bot_url` is additive on the LOGIN branch (empty when unset) — assert the gate outcome, not the
        # exact dict, so a future UX hint does not break an entitlement test again.
        detail: Any = ei.value.detail
        assert detail["error"] == "forbidden"
        assert detail["required_action"] == "login"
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

        with pytest.raises(HTTPException) as ei:
            await ps.create_ticket(ps.TicketRequest(id="bad-1"), cast(Request, _DummyRequest()), db)
        assert ei.value.status_code == 403
        detail_bad: Any = ei.value.detail
        assert detail_bad == {"error": "forbidden", "required_action": None}
    await engine.dispose()


def test_ticket_path_corrupt_policy_fails_closed(monkeypatch):
    monkeypatch.setattr(ps.settings, "stream_signing_secret", "test-secret")
    monkeypatch.setattr(ps.settings, "public_stream_base_url", "https://stream.test")
    asyncio.run(_ticket_flow_corrupt_policy())
