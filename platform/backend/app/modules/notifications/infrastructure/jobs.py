"""EP-4 reliability quick-win #4 — durable notification/broadcast trigger queue.

Instead of running a (potentially large) broadcast INLINE inside an admin HTTP request — which has a
request-timeout ceiling and is lost entirely if the process crashes mid-broadcast — the admin endpoints and the
reminders cron ENQUEUE a `NotificationJob` row (fast, returns immediately) and a single in-process background
worker (`drain_notification_jobs`, registered in `workers.DEFAULT_JOBS`) drains it. Execution goes through the
existing `notifications.py` functions, whose `_deliver` checkpoint-commits every COMMIT_EVERY, so partial
progress survives a restart.

Restart-safety: this is a single in-process drainer that runs jobs synchronously, so between drains NO row is
legitimately `running` — any `running` row is therefore an orphan from a crash mid-execution. Each drain first
reclaims such rows (→ `pending`, or → `failed` past MAX_ATTEMPTS) and retries them. Dedup is checkpoint-granular
(COMMIT_EVERY=25): a re-run re-skips already-sent recipients via the `notification_log` unique key, but a crash
can re-deliver up to COMMIT_EVERY-1 already-sent messages before the dedup log catches up. Each drain processes
a given job id at most once (`seen` guard) so a transient error retries on the NEXT drain, not in a hot loop.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.infrastructure.core_store import core_async_session
from app.infrastructure.database import async_session
from app.infrastructure.models import NotificationJob
from app.modules.notifications.infrastructure.service import (
    broadcast,
    notify_first_watch_upsell,
    notify_new_content,
    run_reminders,
)
from app.shared.time_utils import utcnow

logger = logging.getLogger("tezkino.notification_jobs")

VALID_KINDS = ("reminders", "new_content", "broadcast", "first_watch_upsell")
# Bounded crash/error retries: a job re-picked this many times (across crashes or transient errors) is marked
# `failed` instead of retried, so a poison job can't loop forever.
MAX_ATTEMPTS = 3


# --------------------------------------------------------------------------- enqueue


async def enqueue_job(db: AsyncSession, kind: str, params: dict[str, Any]) -> int:
    """Append a pending job row and commit (the durable trigger). Returns the new job id. Fast — the caller
    (an admin endpoint / cron) returns immediately while the worker does the actual delivery."""
    if kind not in VALID_KINDS:
        raise ValueError(f"unknown notification job kind: {kind!r}")
    job = NotificationJob(kind=kind, params=json.dumps(params), status="pending")
    db.add(job)
    await db.commit()
    return job.id


# --------------------------------------------------------------------------- drain internals


async def _reclaim_orphaned(db: AsyncSession) -> int:
    """Reset rows stuck in `running` (owner process crashed mid-run) back to `pending`, or `failed` once they've
    burned MAX_ATTEMPTS. Safe because the single in-process drainer runs jobs synchronously → no row is ever
    legitimately `running` between drains. Returns the number of rows reclaimed."""
    rows = (await db.execute(select(NotificationJob).where(NotificationJob.status == "running"))).scalars().all()
    for job in rows:
        if job.attempts >= MAX_ATTEMPTS:
            job.status = "failed"
            job.error = f"reclaimed after crash mid-run; exceeded MAX_ATTEMPTS ({MAX_ATTEMPTS})"
            job.finished_at = utcnow()
        else:
            job.status = "pending"
    if rows:
        await db.commit()
        logger.warning("reclaimed %d orphaned notification job(s) after a restart", len(rows))
    return len(rows)


async def _claim_next(db: AsyncSession, exclude_ids: set[int]) -> tuple[int, str, str, int] | None:
    """Claim the oldest pending job not already handled this drain → mark it `running` (attempt++). Returns
    (id, kind, params_json, attempts) or None when the queue is drained."""
    stmt = select(NotificationJob).where(NotificationJob.status == "pending")
    if exclude_ids:
        stmt = stmt.where(NotificationJob.id.not_in(exclude_ids))
    job = (await db.execute(stmt.order_by(NotificationJob.id).limit(1))).scalar_one_or_none()
    if job is None:
        return None
    job.status = "running"
    job.attempts += 1
    job.started_at = utcnow()
    await db.commit()
    return job.id, job.kind, job.params, job.attempts


async def _execute(
    kind: str, params_str: str, db: AsyncSession, core_session_factory: async_sessionmaker[AsyncSession]
) -> dict[str, int]:
    """Dispatch a claimed job to its `notifications.py` function on the platform session `db`. Reminders is
    cross-store, so it opens a core-store session for the resume scan."""
    params = json.loads(params_str or "{}")
    if kind == "broadcast":
        return await broadcast(
            db, params["text"], category=params.get("category", "promos"), dry_run=bool(params.get("dry_run", False))
        )
    if kind == "new_content":
        return await notify_new_content(
            db,
            title=params["title"],
            numeric_id=params["numeric_id"],
            custom_code=params.get("custom_code"),
            content_type=params["content_type"],
            dry_run=bool(params.get("dry_run", False)),
        )
    if kind == "reminders":
        async with core_session_factory() as core_db:
            return await run_reminders(
                core_db, db, stale_days=int(params.get("stale_days", 3)), dry_run=bool(params.get("dry_run", False))
            )
    if kind == "first_watch_upsell":
        return await notify_first_watch_upsell(
            db,
            telegram_id=int(params["telegram_id"]),
            category=params.get("category", "promos"),
            dry_run=bool(params.get("dry_run", False)),
        )
    raise ValueError(f"unknown notification job kind: {kind!r}")


# --------------------------------------------------------------------------- drain worker


async def drain_notification_jobs(
    session_factory: async_sessionmaker[AsyncSession] = async_session,
    core_session_factory: async_sessionmaker[AsyncSession] = core_async_session,
) -> dict[str, int]:
    """Reclaim crash-orphaned rows, then run every pending job to completion. Registered in `workers.DEFAULT_JOBS`
    (periodic). Returns {processed, failed} for the current pass. Each job runs in its own session so one bad job
    can't poison the batch; a failing job retries on later drains until it either succeeds or hits MAX_ATTEMPTS."""
    async with session_factory() as db:
        await _reclaim_orphaned(db)

    processed = failed = 0
    seen: set[int] = set()
    while True:
        async with session_factory() as claim_db:
            claimed = await _claim_next(claim_db, seen)
        if claimed is None:
            break
        job_id, kind, params_str, attempts = claimed
        seen.add(job_id)

        result: dict[str, int] | None = None
        error: str | None = None
        async with session_factory() as exec_db:
            try:
                result = await _execute(kind, params_str, exec_db, core_session_factory)
            except Exception as exc:
                error = repr(exc)
                await exec_db.rollback()  # execution session may be poisoned → finalize in a clean one

        async with session_factory() as fin_db:
            job = await fin_db.get(NotificationJob, job_id)
            if job is None:  # defensive: row vanished (manual delete) — nothing to finalize
                continue
            if error is None:
                job.status = "done"
                job.result = json.dumps(result)
                job.error = None  # a prior errored attempt may have left a stale message; a clean retry clears it
                job.finished_at = utcnow()
                processed += 1
            elif attempts >= MAX_ATTEMPTS:
                job.status = "failed"
                job.error = error
                job.finished_at = utcnow()
                failed += 1
                logger.error(
                    "notification job %d (%s) failed permanently after %d attempts: %s", job_id, kind, attempts, error
                )
            else:
                job.status = "pending"  # retry on the NEXT drain (dedup is checkpoint-granular; see module docstring)
                job.error = error
                logger.warning(
                    "notification job %d (%s) errored (attempt %d), will retry: %s", job_id, kind, attempts, error
                )
            await fin_db.commit()

    return {"processed": processed, "failed": failed}
