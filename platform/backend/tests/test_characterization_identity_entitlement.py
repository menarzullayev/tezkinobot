"""Characterization of identity and access decisions, pinned before the identity_auth / access_entitlement moves.

These tests describe what the current code does; they are not a specification change. They cover the outcomes the
feature moves must keep: every gate type and its allow/deny, the viewer-binding and paid-source policy sets, token
verification for expired, malformed, wrong-type, wrong-secret and another user's tokens, and the admin bearer check.
Refresh rotation, promo limits and the ticket/viewer binding are pinned by their existing suites (see the PR).
"""

import asyncio
import datetime as dt
from typing import Any

import jwt
import pytest
from fastapi import HTTPException

from app.admin_auth import require_admin
from app.auth import create_access_token, create_refresh_token, verify_token, verify_token_payload
from app.config import get_settings
from app.entitlement import (
    AccessPolicy,
    ChannelMembershipGate,
    EntitlementContext,
    FreePublicGate,
    PayPerFilmGate,
    PremiumGate,
    RequiredAction,
    ViewerIdentity,
    is_paid,
    is_viewer_bound,
    parse_access_policy,
    policy_allows_source,
)

VIEWER = ViewerIdentity(telegram_id=777)
CHANNEL = -100123


def _member(value: bool) -> Any:
    async def _check(channel_id: int, telegram_id: int) -> bool:
        return value

    return _check


def _grant(value: bool) -> Any:
    async def _read(telegram_id: int, scope: str, content_ref: str) -> bool:
        return value

    return _read


def _evaluate(gate: Any, policy: AccessPolicy, viewer: ViewerIdentity | None) -> Any:
    ctx = EntitlementContext(content_id="18390", access_policy=policy, viewer=viewer)
    return asyncio.run(gate.evaluate(ctx))


# ── gate outcomes: (allow, reason, required_action) exactly as the current code returns them ─────────────────────────


@pytest.mark.parametrize(
    ("gate_factory", "policy", "viewer", "allow", "reason", "action"),
    [
        (FreePublicGate, AccessPolicy.FREE_PUBLIC, None, True, "", None),
        (FreePublicGate, AccessPolicy.FREE_PUBLIC, VIEWER, True, "", None),
        (
            lambda: ChannelMembershipGate(channel_id=CHANNEL, is_member=_member(True)),
            AccessPolicy.CHANNEL_GATED,
            None,
            False,
            "viewer_required",
            RequiredAction.LOGIN,
        ),
        (
            lambda: ChannelMembershipGate(channel_id=CHANNEL, is_member=_member(True)),
            AccessPolicy.CHANNEL_GATED,
            VIEWER,
            True,
            "",
            None,
        ),
        (
            lambda: ChannelMembershipGate(channel_id=CHANNEL, is_member=_member(False)),
            AccessPolicy.CHANNEL_GATED,
            VIEWER,
            False,
            "not_a_member",
            RequiredAction.JOIN_CHANNEL,
        ),
        (lambda: PremiumGate(grant_reader=_grant(True)), AccessPolicy.PREMIUM, VIEWER, True, "", None),
        (
            lambda: PremiumGate(grant_reader=_grant(False)),
            AccessPolicy.PREMIUM,
            VIEWER,
            False,
            "premium_required",
            RequiredAction.PREMIUM_REQUIRED,
        ),
        (
            lambda: PremiumGate(grant_reader=_grant(True)),
            AccessPolicy.PREMIUM,
            None,
            False,
            "viewer_required",
            RequiredAction.LOGIN,
        ),
        (lambda: PayPerFilmGate(grant_reader=_grant(True)), AccessPolicy.PAY_PER_FILM, VIEWER, True, "", None),
        (
            lambda: PayPerFilmGate(grant_reader=_grant(False)),
            AccessPolicy.PAY_PER_FILM,
            VIEWER,
            False,
            "purchase_required",
            RequiredAction.PURCHASE_REQUIRED,
        ),
        (
            lambda: PayPerFilmGate(grant_reader=_grant(True)),
            AccessPolicy.PAY_PER_FILM,
            None,
            False,
            "viewer_required",
            RequiredAction.LOGIN,
        ),
    ],
    ids=[
        "free-anonymous",
        "free-viewer",
        "channel-no-viewer-login",
        "channel-member",
        "channel-not-member-join",
        "premium-granted",
        "premium-not-granted",
        "premium-no-viewer",
        "ppf-granted",
        "ppf-not-granted",
        "ppf-no-viewer",
    ],
)
def test_gate_outcome(
    gate_factory: Any,
    policy: AccessPolicy,
    viewer: Any,
    allow: bool,
    reason: str,
    action: RequiredAction | None,
) -> None:
    decision = _evaluate(gate_factory(), policy, viewer)
    assert decision.allow is allow
    assert decision.reason == reason
    assert decision.required_action is action  # None is compared explicitly, not skipped


def test_channel_gate_without_channel_is_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "entitlement_channel_id", 0)
    decision = _evaluate(
        ChannelMembershipGate(channel_id=None, is_member=_member(True)), AccessPolicy.CHANNEL_GATED, VIEWER
    )
    assert (decision.allow, decision.reason, decision.required_action) == (
        False,
        "channel_not_configured",
        RequiredAction.JOIN_CHANNEL,
    )


def test_channel_gate_membership_error_never_allows() -> None:
    async def _boom(channel_id: int, telegram_id: int) -> bool:
        raise RuntimeError("telegram down")

    decision = _evaluate(ChannelMembershipGate(channel_id=CHANNEL, is_member=_boom), AccessPolicy.CHANNEL_GATED, VIEWER)
    assert (decision.allow, decision.reason, decision.required_action) == (
        False,
        "membership_check_failed",
        RequiredAction.JOIN_CHANNEL,
    )


def test_blocking_channel_is_the_first_chat_the_viewer_is_not_in() -> None:
    other = -100456
    members = {CHANNEL: True, other: False}

    async def _check(channel_id: int, telegram_id: int) -> bool:
        return members[channel_id]

    ctx = EntitlementContext(
        content_id="18390",
        access_policy=AccessPolicy.CHANNEL_GATED,
        viewer=VIEWER,
        required_channels=(CHANNEL, other),
    )
    decision = asyncio.run(ChannelMembershipGate(channel_id=None, is_member=_check).evaluate(ctx))
    assert decision.allow is False
    assert decision.reason == "not_a_member"
    assert decision.blocking_channel == other


def test_grant_reader_exception_denies_premium_and_pay_per_film() -> None:
    async def _raise(telegram_id: int, scope: str, content_ref: str) -> bool:
        raise RuntimeError("db down")

    premium = _evaluate(PremiumGate(grant_reader=_raise), AccessPolicy.PREMIUM, VIEWER)
    assert (premium.allow, premium.reason, premium.required_action) == (
        False,
        "premium_required",
        RequiredAction.PREMIUM_REQUIRED,
    )
    ppf = _evaluate(PayPerFilmGate(grant_reader=_raise), AccessPolicy.PAY_PER_FILM, VIEWER)
    assert (ppf.allow, ppf.reason, ppf.required_action) == (
        False,
        "purchase_required",
        RequiredAction.PURCHASE_REQUIRED,
    )


def test_pay_per_film_with_a_non_numeric_content_id_is_denied_without_a_lookup() -> None:
    from app.entitlement import _default_grant_reader

    # The film scope needs the numeric catalog id; a custom code cannot be matched, so the grant read returns False.
    assert asyncio.run(_default_grant_reader(777, "film", "not-a-number")) is False


# ── policy sets and the paid-source veto ────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("policy", "viewer_bound", "paid"),
    [
        (AccessPolicy.FREE_PUBLIC, False, False),
        (AccessPolicy.CHANNEL_GATED, True, False),
        (AccessPolicy.PREMIUM, True, True),
        (AccessPolicy.PAY_PER_FILM, True, True),
    ],
)
def test_policy_sets(policy: AccessPolicy, viewer_bound: bool, paid: bool) -> None:
    assert is_viewer_bound(policy) is viewer_bound
    assert is_paid(policy) is paid


@pytest.mark.parametrize(
    ("policy", "source", "allowed"),
    [
        (AccessPolicy.PREMIUM, "proxy", False),
        (AccessPolicy.PAY_PER_FILM, "proxy", False),
        (AccessPolicy.PREMIUM, "telegram", True),
        (AccessPolicy.PAY_PER_FILM, "telegram", True),
        (AccessPolicy.CHANNEL_GATED, "proxy", True),
        (AccessPolicy.FREE_PUBLIC, "proxy", True),
    ],
)
def test_paid_source_veto(policy: AccessPolicy, source: str, allowed: bool) -> None:
    assert policy_allows_source(policy, source) is allowed


def test_parse_access_policy() -> None:
    assert parse_access_policy("channel_gated") is AccessPolicy.CHANNEL_GATED
    assert parse_access_policy("free_public") is AccessPolicy.FREE_PUBLIC
    assert parse_access_policy("premuim") is None  # operator typo: unknown → None (caller fails closed)
    assert parse_access_policy(None) is AccessPolicy.FREE_PUBLIC  # missing value → the default policy


# ── token verification ──────────────────────────────────────────────────────────────────────────────────────────────


def test_access_token_round_trip_binds_the_subject() -> None:
    token = create_access_token(42, version=3)
    assert verify_token(token) == 42
    payload = verify_token_payload(token)
    assert payload is not None
    assert payload["sub"] == "42"
    assert payload["ver"] == 3
    assert payload["type"] == "access"


def test_another_users_token_verifies_as_that_user_only() -> None:
    # Binding is by the signed subject: the token of user 43 never yields user 42.
    assert verify_token(create_access_token(43)) == 43


def test_expired_token_is_rejected() -> None:
    settings = get_settings()
    past = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=5)
    token = jwt.encode({"sub": "42", "exp": past, "type": "access", "ver": 0}, settings.jwt_secret, algorithm="HS256")
    assert verify_token(token) is None
    assert verify_token_payload(token) is None


def test_malformed_and_foreign_secret_tokens_are_rejected() -> None:
    assert verify_token("not-a-jwt") is None
    forged = jwt.encode(
        {"sub": "42", "exp": dt.datetime.now(dt.UTC) + dt.timedelta(minutes=5), "type": "access", "ver": 0},
        "some-other-secret-value",
        algorithm="HS256",
    )
    assert verify_token(forged) is None


def test_alg_none_and_other_algorithm_tokens_are_rejected() -> None:
    settings = get_settings()
    claims = {"sub": "42", "exp": dt.datetime.now(dt.UTC) + dt.timedelta(minutes=5), "type": "access"}
    unsigned = jwt.encode(claims, "", algorithm="none")
    other_alg = jwt.encode(claims, settings.jwt_secret, algorithm="HS512")  # right secret, wrong algorithm
    assert verify_token(unsigned) is None
    assert verify_token(other_alg) is None


def test_token_without_a_numeric_subject_is_rejected() -> None:
    settings = get_settings()
    exp = dt.datetime.now(dt.UTC) + dt.timedelta(minutes=5)
    no_sub = jwt.encode({"exp": exp, "type": "access"}, settings.jwt_secret, algorithm="HS256")
    text_sub = jwt.encode({"sub": "abc", "exp": exp, "type": "access"}, settings.jwt_secret, algorithm="HS256")
    assert verify_token(no_sub) is None
    assert verify_token(text_sub) is None  # a signed token with a non-numeric subject is rejected, never raises


def test_wrong_token_type_is_rejected() -> None:
    refresh = create_refresh_token(42)
    assert verify_token(refresh) is None  # access check refuses a refresh token
    assert verify_token(refresh, "refresh") == 42


# ── admin bearer check ──────────────────────────────────────────────────────────────────────────────────────────────


def test_admin_requires_the_configured_bearer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "admin_token", "adm-token-value")
    require_admin("Bearer adm-token-value")  # accepted: returns None
    for header in (None, "", "Bearer wrong", "Basic adm-token-value", "adm-token-value"):
        with pytest.raises(HTTPException) as err:
            require_admin(header)
        assert err.value.status_code == 403


def test_admin_is_closed_when_no_token_is_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "admin_token", "")
    with pytest.raises(HTTPException) as err:
        require_admin("Bearer ")
    assert err.value.status_code == 403
