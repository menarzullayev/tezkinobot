"""EP-4 — notifications / retention engine.

Pure, testable selection + composition + dedup logic, plus a thin best-effort delivery adapter over the
pyrogram `tg_client` (a no-op skip when the bot isn't connected, so this is safe without live credentials).

Categories (per-user opt-in, default ON): new_content, new_episode, reminders, promos. Every send is deduped
via `notification_log` (unique per user+key) so an event never double-fires. Delivery is the cheapest retention
lever for a Telegram-native product (free bot messages), so the engine is first-class even before the bot runs.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from app.infrastructure.models import NotificationLog, NotificationPref, TitleFollow, User
from .time_utils import as_naive_utc, utcnow

logger = logging.getLogger(__name__)
settings = get_settings()

# The per-category default when a user has no explicit preference row → opted in.
PREF_FIELDS = ("new_content", "new_episode", "reminders", "promos")

# Delivery pacing: a small gap between sends keeps well under Telegram's ~30 msg/s bot limit; a batch commit
# every N persists dedup-log rows incrementally so a mid-batch crash only re-sends the current chunk, not all.
SEND_GAP_SECONDS = 0.05
COMMIT_EVERY = 25


# --------------------------------------------------------------------------- preferences


async def get_prefs(db: AsyncSession, telegram_id: int) -> dict[str, bool]:
    """The user's notification prefs (all True by default when no row exists)."""
    row = (
        await db.execute(select(NotificationPref).where(NotificationPref.user_telegram_id == telegram_id))
    ).scalar_one_or_none()
    if row is None:
        return dict.fromkeys(PREF_FIELDS, True)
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
    """Record a send; returns False if it was already logged (lost a dedup race). Caller commits.

    A SAVEPOINT isolates the insert so a unique-race IntegrityError unwinds ONLY this row — without it, a bare
    failed flush poisons the async session (next op → PendingRollbackError), aborting the whole delivery batch."""
    try:
        async with db.begin_nested():
            db.add(NotificationLog(user_telegram_id=telegram_id, kind=kind, dedup_key=dedup_key))
            await db.flush()
        return True
    except IntegrityError:
        return False


def _watch_url(numeric_id: int) -> str:
    """Deep link to a title. ``/code/:numericId`` is a CINEMA route — it does not exist in the library SPA,
    so this must build on ``cinema_base_url``, never ``web_base_url`` (that one is the File Manager surface)."""
    return f"{settings.cinema_base_url.rstrip('/')}/code/{numeric_id}"


def compose_new_content(*, title: str, numeric_id: int, content_type: str) -> str:
    """The new-arrival message (Uzbek) with a deep link to the title."""
    kind = {"series": "Yangi serial", "cartoon": "Yangi multfilm"}.get(content_type, "Yangi kino")
    url = _watch_url(numeric_id)
    return f"🎬 {kind}: {title}\nEndi tomosha qilsa bo'ladi 👉 {url}"


def compose_reminder(*, title: str, numeric_id: int) -> str:
    url = _watch_url(numeric_id)
    return f'⏳ "{title}" ni tomosha qilishni tugatmadingiz. Davom eting 👉 {url}'


def compose_first_watch_upsell() -> str:
    """ADR-017 first-watch CTA (Uzbek). GENERIC on purpose — it never names the title watched (over-the-shoulder
    privacy: the DM is often visible on a shared screen). Peak-intent follow + a SOFT premium mention framed
    'tez orada' (D3 payments isn't live yet, so no purchase flow is promised). Plain text like the other
    compose_* messages (sent verbatim via `send_to`, no markup)."""
    channel = settings.entitlement_channel_url.strip()
    follow = (
        f"Kanalga a'zo bo'lib, yangi kinolarni birinchi bo'lib ko'ring 👉 {channel}"
        if channel
        else "Kanalga a'zo bo'lib, yangi kinolarni birinchi bo'lib ko'ring."
    )
    return f"Yoqdimi? 🍿\n{follow}\n\nTez orada — Premium: reklamasiz va yuqori sifat."


async def send_to(telegram_id: int, text: str) -> bool:
    """Best-effort delivery via the bot. Returns True if sent. No-op (False) when the bot isn't connected —
    so the engine is safe to run without live credentials; it simply logs skips. Handles Telegram FloodWait by
    sleeping the requested cooldown and retrying once."""
    # Not app.infrastructure.resilience.external_retry (permanent, 0008.97): a send is not idempotent, and Telegram's retry_after must be waited in full.
    from app.infrastructure.telegram import tg_client

    if not getattr(tg_client, "is_connected", False):
        logger.info("notify skip (bot offline) → %s", telegram_id)
        return False
    try:
        from pyrogram.errors import FloodWait

        for attempt in (1, 2):
            try:
                await tg_client.send_message(telegram_id, text)
                return True
            except FloodWait as fw:  # rate-limited → honor the cooldown, retry once
                wait = int(getattr(fw, "value", getattr(fw, "x", 1)) or 1)
                logger.warning("notify FloodWait %ss (attempt %d) → %s", wait, attempt, telegram_id)
                if attempt == 2:
                    return False
                await asyncio.sleep(wait)
        return False
    except Exception as exc:
        logger.warning("notify send failed → %s: %s", telegram_id, exc)
        return False


async def _deliver(
    db: AsyncSession, recipients: list[int], kind: str, dedup_key: str, text: str, dry_run: bool
) -> dict[str, int]:
    """Shared send loop: skip already-sent, SEND-then-log-on-success (offline/failed → retried next run),
    paced by SEND_GAP_SECONDS, committed every COMMIT_EVERY for crash-safety. Returns counts."""
    sent = skipped = 0
    since_commit = 0
    for tid in recipients:
        if await already_sent(db, tid, dedup_key):
            skipped += 1
            continue
        if dry_run:
            continue
        if await send_to(tid, text):
            await _mark_sent(db, tid, kind, dedup_key)
            sent += 1
            since_commit += 1
            if since_commit >= COMMIT_EVERY:
                await db.commit()
                since_commit = 0
        else:
            skipped += 1
        await asyncio.sleep(SEND_GAP_SECONDS)
    if not dry_run:
        await db.commit()
    return {"recipients": len(recipients), "sent": sent, "skipped": skipped}


# --------------------------------------------------------------------------- triggers


async def notify_new_content(
    db: AsyncSession,
    *,
    title: str,
    numeric_id: int,
    custom_code: str | None,
    content_type: str,
    dry_run: bool = False,
) -> dict[str, int]:
    """Notify new-content subscribers about a freshly published title. Deduped per user (never double-sends).
    Returns {recipients, sent, skipped}. `dry_run` computes recipients + dedup without sending."""
    key = f"new_content:{custom_code or numeric_id}"
    recipients = await opted_in_recipients(db, "new_content")
    text = compose_new_content(title=title, numeric_id=numeric_id, content_type=content_type)
    return await _deliver(db, recipients, "new_content", key, text, dry_run)


async def notify_first_watch_upsell(
    db: AsyncSession, *, telegram_id: int, category: str = "promos", dry_run: bool = False
) -> dict[str, int]:
    """ADR-017 — deliver the one-time first-watch CTA to a single VERIFIED viewer (telegram_id from initData).

    Gated on that viewer's opt-in for `category` (opted out → no send) and deduped once-ever by the
    `first_watch_upsell:<telegram_id>` key, so the CTA fires at most once per user forever regardless of how many
    times they watch. Returns {recipients, sent, skipped}."""
    if category not in PREF_FIELDS:
        raise ValueError(f"unknown category: {category!r}")
    prefs = await get_prefs(db, telegram_id)
    if not prefs[category]:
        return {"recipients": 0, "sent": 0, "skipped": 0}  # opted out → respect it, never send
    key = f"first_watch_upsell:{telegram_id}"
    text = compose_first_watch_upsell()
    return await _deliver(db, [telegram_id], "first_watch_upsell", key, text, dry_run)


async def resume_reminder_candidates(
    core_db: AsyncSession, db: AsyncSession, *, stale_days: int = 3, now: Any | None = None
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


async def run_reminders(
    core_db: AsyncSession, db: AsyncSession, *, stale_days: int = 3, now: Any | None = None, dry_run: bool = False
) -> dict[str, int]:
    """Send a 'finish what you started' nudge to each reminder candidate (per-title text + dedup key). Paced +
    batch-committed like the other triggers. Meant to run on a schedule (cron/worker) or via the admin trigger."""
    cands = await resume_reminder_candidates(core_db, db, stale_days=stale_days, now=now)
    sent = skipped = since_commit = 0
    for c in cands:
        if dry_run:
            continue
        text = compose_reminder(title=c["title"], numeric_id=c["numeric_id"])
        if await send_to(c["telegram_id"], text):
            await _mark_sent(db, c["telegram_id"], "reminder", c["dedup_key"])
            sent += 1
            since_commit += 1
            if since_commit >= COMMIT_EVERY:
                await db.commit()
                since_commit = 0
        else:
            skipped += 1
        await asyncio.sleep(SEND_GAP_SECONDS)
    if not dry_run:
        await db.commit()
    return {"candidates": len(cands), "sent": sent, "skipped": skipped}


async def broadcast(db: AsyncSession, text: str, *, category: str = "promos", dry_run: bool = False) -> dict[str, int]:
    """Admin broadcast to an opted-in segment (default: promos). Deduped by a per-broadcast key so re-runs of
    the SAME text don't re-hit users. Returns {recipients, sent, skipped}."""
    import hashlib

    recipients = await opted_in_recipients(db, category)
    key = f"broadcast:{hashlib.sha256(text.encode('utf-8')).hexdigest()[:24]}"
    return await _deliver(db, recipients, "broadcast", key, text, dry_run)
