"""ADR-017 — first-watch upsell CTA.

Pins the load-bearing invariants: the signal keys off an AUTHENTICATED watch (verified telegram_id at
POST /v1/ticket), NOT the inflatable views_count; the CTA is generic (never names the title — over-the-shoulder
privacy) with a follow + soft 'tez orada' premium hint; it is opt-in (opted-out users never receive it); and it
fires at most once per user forever via the `first_watch_upsell:<tid>` dedup key. Delivery (`send_to`) is patched
to a capturing fake so no live bot is needed; route coroutines are called directly (the platform test style).
"""

import asyncio
import hashlib
import hmac
import json
import time
from urllib.parse import urlencode
from typing import Any

from core.db.models import Base as CoreBase
from starlette.requests import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.modules.notifications.infrastructure.service as notif
import app.modules.notifications.domain.policy as policy
import app.presentation.api.public_stream as ps
from app.infrastructure.database import Base as PlatformBase
from app.infrastructure.models import NotificationJob, NotificationLog, User
from app.modules.notifications.infrastructure.jobs import drain_notification_jobs
from app.modules.notifications.domain.policy import compose_first_watch_upsell
from app.modules.notifications.infrastructure.service import (
    already_sent,
    notify_first_watch_upsell,
    set_prefs,
)

ADMIN_TOKEN = "test-admin-token"  # noqa: S105
BOT_TOKEN = "123456:TEST-BOT-TOKEN-abcDEF"  # noqa: S105

_SENT: list[Any] = []


def _dummy_request() -> Request:
    """A real request over https with no headers: create_ticket reads only the scheme and headers."""
    return Request(
        {
            "type": "http",
            "scheme": "https",
            "method": "POST",
            "path": "/",
            "headers": [],
            "query_string": b"",
            "server": ("test", 443),
        }
    )


async def _fake_send(telegram_id: int, text: str) -> bool:
    _SENT.append((telegram_id, text))
    return True


async def _db(base):
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(base.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def _sign_init_data(bot_token: str, user_id: int) -> str:
    fields = {
        "auth_date": str(int(time.time())),
        "user": json.dumps({"id": user_id, "first_name": "Test"}, separators=(",", ":")),
    }
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode({**fields, "hash": digest})


# --------------------------------------------------------------------------- compose: generic + privacy


def test_compose_first_watch_upsell_is_generic(monkeypatch):
    monkeypatch.setattr(policy.settings, "entitlement_channel_url", "")
    msg = compose_first_watch_upsell()
    assert "a'zo" in msg  # follow CTA present
    assert "Premium" in msg  # soft premium mention
    assert "Tez orada" in msg  # coming-soon framing (D3 payments not live yet)
    # PRIVACY: the CTA takes no title argument → structurally cannot name the watched film.
    assert "Superqiz" not in msg
    # A configured channel URL is included as the follow target.
    monkeypatch.setattr(policy.settings, "entitlement_channel_url", "https://t.me/tezkino")
    assert "https://t.me/tezkino" in compose_first_watch_upsell()


# --------------------------------------------------------------------------- notify: once-ever + opt-out


async def _upsell_flow():
    _SENT.clear()
    engine, Session = await _db(PlatformBase)
    async with Session() as db:
        db.add_all([User(telegram_id=1), User(telegram_id=2)])
        await db.commit()
        await set_prefs(db, 2, promos=False)  # user 2 opts out of promos
        await db.commit()

        # first authed watch for user 1 → sends exactly ONE, dedup key logged
        r1 = await notify_first_watch_upsell(db, telegram_id=1)
        assert r1 == {"recipients": 1, "sent": 1, "skipped": 0}
        assert _SENT and _SENT[0][0] == 1
        assert await already_sent(db, 1, "first_watch_upsell:1")

        # second watch → already_sent → no re-send
        _SENT.clear()
        r2 = await notify_first_watch_upsell(db, telegram_id=1)
        assert r2["sent"] == 0 and r2["skipped"] == 1
        assert _SENT == []

        # opted-out user 2 → not sent at all, no dedup row written
        _SENT.clear()
        r3 = await notify_first_watch_upsell(db, telegram_id=2)
        assert r3 == {"recipients": 0, "sent": 0, "skipped": 0}
        assert _SENT == []
        assert not await already_sent(db, 2, "first_watch_upsell:2")
    await engine.dispose()


def test_first_watch_upsell_sends_once_and_respects_opt_out(monkeypatch):
    monkeypatch.setattr(notif, "send_to", _fake_send)
    asyncio.run(_upsell_flow())


# --------------------------------------------------------------------------- end-to-end via /v1/ticket + queue


async def _ticket_flow():
    _SENT.clear()
    peng, PS = await _db(PlatformBase)
    ceng, CS = await _db(CoreBase)  # unused by first_watch_upsell, but the drain signature needs a core factory

    # a plain free_public title (no access_policy → column default) plays anonymously.
    async with PS() as db:
        await ps.admin_register(
            ps.AdminRegisterRequest(id="film-1", messageId=1), db, authorization=f"Bearer {ADMIN_TOKEN}"
        )

    init_data = _sign_init_data(BOT_TOKEN, user_id=555)

    # first AUTHENTICATED watch → exactly one first_watch_upsell job enqueued (keyed by the verified telegram_id)
    async with PS() as db:
        res = await ps.create_ticket(
            ps.TicketRequest(id="film-1"), _dummy_request(), db, x_telegram_init_data=init_data
        )
        assert res["id"] == "film-1" and "sig=" in res["playUrl"]
    async with PS() as db:
        jobs = (await db.execute(select(NotificationJob))).scalars().all()
        assert len(jobs) == 1 and jobs[0].kind == "first_watch_upsell"
        assert json.loads(jobs[0].params)["telegram_id"] == 555

    # drain → delivers ONE CTA, dedup key logged; the message is generic (no title leak)
    res = await drain_notification_jobs(session_factory=PS, core_session_factory=CS)
    assert res == {"processed": 1, "failed": 0}
    assert _SENT and _SENT[0][0] == 555
    assert "film-1" not in _SENT[0][1]  # PRIVACY: the CTA never names the watched title
    async with PS() as db:
        logs = (await db.execute(select(NotificationLog))).scalars().all()
        assert len(logs) == 1 and logs[0].dedup_key == "first_watch_upsell:555"

    # second watch (same viewer) → already_sent pre-check → NO new enqueue, and a drain re-sends nothing
    _SENT.clear()
    async with PS() as db:
        await ps.create_ticket(ps.TicketRequest(id="film-1"), _dummy_request(), db, x_telegram_init_data=init_data)
    async with PS() as db:
        assert len((await db.execute(select(NotificationJob))).scalars().all()) == 1  # queue not spammed
    res = await drain_notification_jobs(session_factory=PS, core_session_factory=CS)
    assert res == {"processed": 0, "failed": 0}
    assert _SENT == []

    # anonymous ticket (no initData → viewer None) → never triggers an upsell
    async with PS() as db:
        await ps.create_ticket(ps.TicketRequest(id="film-1"), _dummy_request(), db)
    async with PS() as db:
        assert len((await db.execute(select(NotificationJob))).scalars().all()) == 1  # still just the one

    await peng.dispose()
    await ceng.dispose()


def test_ticket_first_authed_watch_enqueues_and_delivers_one(monkeypatch):
    monkeypatch.setattr(ps.settings, "admin_token", ADMIN_TOKEN)
    monkeypatch.setattr(ps.settings, "stream_signing_secret", "test-secret")
    monkeypatch.setattr(ps.settings, "public_stream_base_url", "https://stream.test")
    monkeypatch.setattr(ps.settings, "telegram_bot_token", BOT_TOKEN)
    monkeypatch.setattr(ps.settings, "webapp_initdata_max_age_seconds", 86400)
    monkeypatch.setattr(notif, "send_to", _fake_send)
    asyncio.run(_ticket_flow())
