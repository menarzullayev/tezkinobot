"""EP-4 — notifications engine (prefs, follows, recipients, dedup, compose, reminder candidates).

Delivery (`send_to`) is patched to a capturing fake so the pure selection/dedup logic is tested deterministically
without a live bot. Cross-store: prefs/follows/log live in the platform DB, resume in the core DB.
"""

import asyncio
from typing import Any
from datetime import timedelta

from core.db.models import Base as CoreBase
from core.db.models.library import ResumePosition
from core.db.models.media import Movie
from core.db.models.profile import ViewerProfile
from core.db.models.user import User as CoreUser
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.modules.notifications.infrastructure.service as notif
from app.infrastructure.database import Base as PlatformBase
from app.infrastructure.models import User
from app.modules.notifications.domain.policy import compose_new_content, compose_reminder
from app.modules.notifications.infrastructure.service import (
    add_follow,
    broadcast,
    get_prefs,
    list_follows,
    notify_new_content,
    opted_in_recipients,
    remove_follow,
    resume_reminder_candidates,
    run_reminders,
    set_prefs,
)
from app.shared.time_utils import utcnow

_SENT: list[Any] = []


async def _fake_send(telegram_id: int, text: str) -> bool:
    _SENT.append((telegram_id, text))
    return True


async def _db(base):
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(base.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _flow():
    _SENT.clear()
    engine, Session = await _db(PlatformBase)
    async with Session() as db:
        db.add_all([User(telegram_id=1), User(telegram_id=2), User(telegram_id=3)])
        await db.commit()

        # prefs: default all-True; opt user 2 out of new_content
        assert await get_prefs(db, 1) == {"new_content": True, "new_episode": True, "reminders": True, "promos": True}
        await set_prefs(db, 2, new_content=False)
        await db.commit()
        assert (await get_prefs(db, 2))["new_content"] is False
        assert set(await opted_in_recipients(db, "new_content")) == {1, 3}  # 2 opted out; 1,3 default-in
        assert set(await opted_in_recipients(db, "promos")) == {1, 2, 3}  # nobody opted out of promos

        # follows: idempotent add, list, remove
        await add_follow(db, 1, 100)
        await add_follow(db, 1, 100)  # idempotent
        await db.commit()
        assert await list_follows(db, 1) == [100]
        await remove_follow(db, 1, 100)
        await db.commit()
        assert await list_follows(db, 1) == []

        # compose
        msg = compose_new_content(title="Superqiz", numeric_id=18390, content_type="movie")
        assert "Superqiz" in msg and "/code/18390" in msg

        # notify new content: dry-run reports 2 recipients (1,3), sends 0
        dr = await notify_new_content(
            db, title="Superqiz", numeric_id=18390, custom_code="as-18390", content_type="movie", dry_run=True
        )
        assert dr == {"recipients": 2, "sent": 0, "skipped": 0}
        # real run sends to 2
        r1 = await notify_new_content(
            db, title="Superqiz", numeric_id=18390, custom_code="as-18390", content_type="movie"
        )
        assert r1["recipients"] == 2 and r1["sent"] == 2 and r1["skipped"] == 0
        assert {t for t, _ in _SENT} == {1, 3}
        # dedup: re-run sends nothing (all already logged)
        r2 = await notify_new_content(
            db, title="Superqiz", numeric_id=18390, custom_code="as-18390", content_type="movie"
        )
        assert r2["sent"] == 0 and r2["skipped"] == 2

        # broadcast to promos (all 3), deduped by text on re-run
        _SENT.clear()
        rb = await broadcast(db, "Aksiya bor!", category="promos")
        assert rb["sent"] == 3 and {t for t, _ in _SENT} == {1, 2, 3}
        rb2 = await broadcast(db, "Aksiya bor!", category="promos")
        assert rb2["sent"] == 0 and rb2["skipped"] == 3
    await engine.dispose()


async def _flow_reminders():
    peng, PS = await _db(PlatformBase)
    ceng, CS = await _db(CoreBase)
    async with PS() as pdb, CS() as cdb:
        # platform: user 3 opts out of reminders
        pdb.add_all([User(telegram_id=1), User(telegram_id=2), User(telegram_id=3)])
        await pdb.commit()
        await set_prefs(pdb, 3, reminders=False)
        await pdb.commit()

        # core: users + films + resume rows
        cdb.add_all([CoreUser(telegram_id=1), CoreUser(telegram_id=2), CoreUser(telegram_id=3)])
        stale = Movie(numeric_id=500, title="Stale Film", is_published=True)
        done = Movie(numeric_id=501, title="Done Film", is_published=True)
        opted_out = Movie(numeric_id=502, title="Opted Out Film", is_published=True)
        cdb.add_all([stale, done, opted_out])
        await cdb.flush()
        # resume/favorites are scoped by profile_id (FK to viewer_profiles): one default profile per user
        cdb.add_all(ViewerProfile(id=t, owner_telegram_id=t, name=f"P{t}", name_key=f"p{t}") for t in (1, 2, 3))
        await cdb.flush()
        cdb.add_all(
            [
                ResumePosition(
                    user_telegram_id=1,
                    profile_id=1,
                    mediacontent_id=stale.id,
                    position_seconds=300,
                    duration_seconds=6000,
                ),
                ResumePosition(
                    user_telegram_id=2,
                    profile_id=2,
                    mediacontent_id=done.id,
                    position_seconds=5900,
                    duration_seconds=6000,
                ),
                ResumePosition(
                    user_telegram_id=3,
                    profile_id=3,
                    mediacontent_id=opted_out.id,
                    position_seconds=300,
                    duration_seconds=6000,
                ),
            ]
        )
        await cdb.commit()
        # make every resume "stale" (explicit UPDATE bypasses the onupdate=now)
        old = utcnow() - timedelta(days=10)
        await cdb.execute(update(ResumePosition).values(updated_at=old))
        await cdb.commit()

        cands = await resume_reminder_candidates(cdb, pdb, stale_days=3)
        # user1 = stale unfinished + opted in → candidate; user2 finished (98%) → out; user3 opted out → out
        assert {c["telegram_id"] for c in cands} == {1}
        assert cands[0]["numeric_id"] == 500 and cands[0]["title"] == "Stale Film"
        assert cands[0]["dedup_key"] == "reminder:500"

        # run_reminders delivers to the one candidate (send patched True), deduped on re-run.
        _SENT.clear()
        r1 = await run_reminders(cdb, pdb, stale_days=3)
        assert r1["candidates"] == 1 and r1["sent"] == 1
        assert _SENT[0][0] == 1  # user1 only
        r2 = await run_reminders(cdb, pdb, stale_days=3)
        assert r2["candidates"] == 0 and r2["sent"] == 0  # already reminded
    await peng.dispose()
    await ceng.dispose()


def test_notifications_prefs_follows_recipients_dedup_broadcast(monkeypatch):
    monkeypatch.setattr(notif, "send_to", _fake_send)
    asyncio.run(_flow())


def test_resume_reminder_candidates_cross_store(monkeypatch):
    monkeypatch.setattr(notif, "send_to", _fake_send)
    asyncio.run(_flow_reminders())


def test_watch_links_use_the_cinema_origin_not_the_library():
    """`/code/:numericId` is a CINEMA route; the library SPA has no such route.

    Regression guard: both retention messages were built from `web_base_url` (the File Manager surface),
    so every "come watch this" link pointed at a SPA that cannot render it. Asserting only that the path
    `/code/<id>` appears is NOT enough — that is exactly what let the wrong origin ship.
    """
    from app.config import get_settings

    settings = get_settings()
    for msg in (
        compose_new_content(title="Superqiz", numeric_id=18390, content_type="movie"),
        compose_reminder(title="Superqiz", numeric_id=18390),
    ):
        assert f"{settings.cinema_base_url.rstrip('/')}/code/18390" in msg
        assert settings.web_base_url.rstrip("/") not in msg
