"""EP-4 — notifications / retention engine.

Pure, testable selection + composition + dedup logic, plus a thin best-effort delivery adapter over the
pyrogram `tg_client` (a no-op skip when the bot isn't connected, so this is safe without live credentials).

Categories (per-user opt-in, default ON): new_content, new_episode, reminders, promos. Every send is deduped
via `notification_log` (unique per user+key) so an event never double-fires. Delivery is the cheapest retention
lever for a Telegram-native product (free bot messages), so the engine is first-class even before the bot runs.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Optional

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .models import NotificationLog, NotificationPref, TitleFollow, User
from .time_utils import as_naive_utc, utcnow

logger = logging.getLogger(__name__)
settings = get_settings()

# The per-category default when a user has no explicit preference row → opted in.
PREF_FIELDS = ("new_content", "new_episode", "reminders", "promos")


# --------------------------------------------------------------------------- preferences


async def get_prefs(db: AsyncSession, telegram_id: int) -> dict[str, bool]:
    """The user's notification prefs (all True by default when no row exists)."""
    row = (
        await db.execute(select(NotificationPref).where(NotificationPref.user_telegram_id == telegram_id))
    ).scalar_one_or_none()
    if row is None:
        return {f: True for f in PREF_FIELDS}
    return {f: bool(getattr(row, f)) for f in PREF_FIELDS}


async def set_prefs(db: AsyncSession, telegram_id: int, **flags: bool) -> dict[str, bool]:
    """Upsert the user's prefs (only the given flags change). Caller commits."""
    row = (
        await db.execute(select(NotificationPref).where(NotificationPref.user_telegram_id == telegram_id))
    ).scalar_one_or_none()
    if row is None:
        row = NotificationPref(user_telegram_id=telegram_id)
        db.add(row)
    for field, value in flags.items():
        if field in PREF_FIELDS:
            setattr(row, field, bool(value))
    await db.flush()
    return {f: bool(getattr(row, f)) for f in PREF_FIELDS}


# --------------------------------------------------------------------------- follows


async def add_follow(db: AsyncSession, telegram_id: int, numeric_id: int) -> None:
    """Follow a title/series (idempotent). Caller commits."""
    exists = (
        await db.execute(
            select(TitleFollow.id).where(
                TitleFollow.user_telegram_id == telegram_id, TitleFollow.numeric_id == numeric_id
            )
        )
    ).scalar_one_or_none()
    if exists is not None:
        return
    db.add(TitleFollow(user_telegram_id=telegram_id, numeric_id=numeric_id))
    try:
        await db.flush()
    except IntegrityError:
        pass  # concurrent first-follow won the unique race → already followed (idempotent)


async def remove_follow(db: AsyncSession, telegram_id: int, numeric_id: int) -> None:
    from sqlalchemy import delete

    await db.execute(
        delete(TitleFollow).where(TitleFollow.user_telegram_id == telegram_id, TitleFollow.numeric_id == numeric_id)
    )


async def list_follows(db: AsyncSession, telegram_id: int) -> list[int]:
    rows = (
        (await db.execute(select(TitleFollow.numeric_id).where(TitleFollow.user_telegram_id == telegram_id)))
        .scalars()
        .all()
    )
    return list(rows)


async def followers_of(db: AsyncSession, numeric_id: int) -> list[int]:
    """telegram_ids following a given title (for new-episode alerts)."""
    rows = (
        (await db.execute(select(TitleFollow.user_telegram_id).where(TitleFollow.numeric_id == numeric_id)))
        .scalars()
        .all()
    )
    return list(rows)


# --------------------------------------------------------------------------- recipients


async def opted_in_recipients(db: AsyncSession, category: str) -> list[int]:
    """All bot users NOT opted out of `category` (default opt-in when they have no pref row)."""
    if category not in PREF_FIELDS:
        raise ValueError(f"unknown category: {category!r}")
    pref_col = getattr(NotificationPref, category)
    stmt = (
        select(User.telegram_id)
        .outerjoin(NotificationPref, NotificationPref.user_telegram_id == User.telegram_id)
        .where(or_(NotificationPref.user_telegram_id.is_(None), pref_col.is_(True)))
    )
    return list((await db.execute(stmt)).scalars().all())


# --------------------------------------------------------------------------- dedup + delivery


async def already_sent(db: AsyncSession, telegram_id: int, dedup_key: str) -> bool:
    row = (
        await db.execute(
            select(NotificationLog.id).where(
                NotificationLog.user_telegram_id == telegram_id, NotificationLog.dedup_key == dedup_key
            )
        )
    ).scalar_one_or_none()
    return row is not None


async def _mark_sent(db: AsyncSession, telegram_id: int, kind: str, dedup_key: str) -> bool:
    """Record a send; returns False if it was already logged (lost a dedup race). Caller commits."""
    db.add(NotificationLog(user_telegram_id=telegram_id, kind=kind, dedup_key=dedup_key))
    try:
        await db.flush()
        return True
    except IntegrityError:
        return False


def compose_new_content(*, title: str, numeric_id: int, content_type: str) -> str:
    """The new-arrival message (Uzbek) with a deep link to the title."""
    kind = {"series": "Yangi serial", "cartoon": "Yangi multfilm"}.get(content_type, "Yangi kino")
    url = f"{settings.web_base_url.rstrip('/')}/code/{numeric_id}"
    return f"🎬 {kind}: {title}\nEndi tomosha qilsa bo'ladi 👉 {url}"


def compose_reminder(*, title: str, numeric_id: int) -> str:
    url = f"{settings.web_base_url.rstrip('/')}/code/{numeric_id}"
    return f'⏳ "{title}" ni tomosha qilishni tugatmadingiz. Davom eting 👉 {url}'


async def send_to(telegram_id: int, text: str) -> bool:
    """Best-effort delivery via the bot. Returns True if sent. No-op (False) when the bot isn't connected —
    so the engine is safe to run without live credentials; it simply logs skips."""
    from .telegram import tg_client

    if not getattr(tg_client, "is_connected", False):
        logger.info("notify skip (bot offline) → %s", telegram_id)
        return False
    try:
        await tg_client.send_message(telegram_id, text)
        return True
    except Exception as exc:  # noqa: BLE001 — one bad recipient must not abort a batch
        logger.warning("notify send failed → %s: %s", telegram_id, exc)
        return False


# --------------------------------------------------------------------------- triggers


async def notify_new_content(
    db: AsyncSession,
    *,
    title: str,
    numeric_id: int,
    custom_code: Optional[str],
    content_type: str,
    dry_run: bool = False,
) -> dict[str, int]:
    """Notify new-content subscribers about a freshly published title. Deduped per user (never double-sends).
    Returns {recipients, sent, skipped}. `dry_run` computes recipients + dedup without sending."""
    key = f"new_content:{custom_code or numeric_id}"
    recipients = await opted_in_recipients(db, "new_content")
    text = compose_new_content(title=title, numeric_id=numeric_id, content_type=content_type)
    sent = skipped = 0
    for tid in recipients:
        if await already_sent(db, tid, key):
            skipped += 1
            continue
        if dry_run:
            continue
        # Send FIRST, log only on success → a failed/offline send is NOT deduped and gets retried next run
        # (rather than silently consuming the recipient).
        if await send_to(tid, text):
            await _mark_sent(db, tid, "new_content", key)
            sent += 1
        else:
            skipped += 1
    if not dry_run:
        await db.commit()
    return {"recipients": len(recipients), "sent": sent, "skipped": skipped}


async def resume_reminder_candidates(
    core_db: AsyncSession, db: AsyncSession, *, stale_days: int = 3, now: Optional[Any] = None
) -> list[dict[str, Any]]:
    """Users with a stale, unfinished resume who are opted into reminders and not already reminded for it.
    Cross-store (resume in core, prefs/log in platform). Returns dicts ready for compose_reminder + send."""
    from core.db.models.library import ResumePosition
    from sqlalchemy.orm import selectinload

    cutoff = as_naive_utc(now or utcnow()) - timedelta(days=stale_days)
    stmt = (
        select(ResumePosition)
        .where(ResumePosition.updated_at < cutoff, ResumePosition.position_seconds > 0)
        .options(selectinload(ResumePosition.mediacontent))
    )
    rows = (await core_db.execute(stmt)).scalars().all()

    out: list[dict[str, Any]] = []
    for r in rows:
        mc = r.mediacontent
        if mc is None:
            continue
        dur = r.duration_seconds or 0
        if dur > 0 and r.position_seconds / dur >= 0.95:
            continue  # finished
        prefs = await get_prefs(db, r.user_telegram_id)
        if not prefs["reminders"]:
            continue
        key = f"reminder:{mc.numeric_id}"
        if await already_sent(db, r.user_telegram_id, key):
            continue
        out.append(
            {
                "telegram_id": r.user_telegram_id,
                "numeric_id": mc.numeric_id,
                "title": mc.title,
                "dedup_key": key,
            }
        )
    return out


async def broadcast(db: AsyncSession, text: str, *, category: str = "promos", dry_run: bool = False) -> dict[str, int]:
    """Admin broadcast to an opted-in segment (default: promos). Deduped by a per-broadcast key so re-runs of
    the SAME text don't re-hit users. Returns {recipients, sent, skipped}."""
    import hashlib

    recipients = await opted_in_recipients(db, category)
    key = f"broadcast:{hashlib.sha256(text.encode('utf-8')).hexdigest()[:24]}"
    sent = skipped = 0
    for tid in recipients:
        if await already_sent(db, tid, key):
            skipped += 1
            continue
        if dry_run:
            continue
        if await send_to(tid, text):
            await _mark_sent(db, tid, "broadcast", key)
            sent += 1
        else:
            skipped += 1
    if not dry_run:
        await db.commit()
    return {"recipients": len(recipients), "sent": sent, "skipped": skipped}
