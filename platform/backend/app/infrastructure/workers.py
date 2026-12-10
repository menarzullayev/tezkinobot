"""Background workers — lightweight in-process periodic tasks (no Celery/APScheduler; YAGNI).

Each job runs on its own asyncio loop at a fixed interval, is exception-isolated (one failure never kills the
loop), and is cancelled cleanly on shutdown. Started/stopped from the app lifespan. When the workload outgrows
in-process scheduling (multiple replicas, heavy jobs), promote to a dedicated worker process.
"""

import asyncio
import logging

from collections.abc import Awaitable, Callable, Iterable

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.infrastructure import analytics
from app.modules.access_entitlement.infrastructure import gate_intent
from .database import async_session
from app.infrastructure.dml_rowcount import dml_rowcount
from .models import LoginCode
from app.modules.notifications.infrastructure.jobs import drain_notification_jobs
from app.shared.time_utils import utcnow

logger = logging.getLogger("tezkino.workers")

# Self-healing backoff: on consecutive failures a job's wait escalates (capped exponential) so a persistent fault
# (DB outage, broken dependency) neither spams identical tracebacks nor hammers the failing dependency; the first
# success resets it to the normal interval. Cap the exponent so `interval * 2**exp` can't blow up before the
# seconds cap bites, and cap the total wait at 10 minutes.
MAX_BACKOFF_SECONDS = 600.0
BACKOFF_EXP_CAP = 6


def _backoff_delay(interval_seconds: float, failures: int) -> float:
    """Wait before the next run: the normal interval on success (`failures == 0`), else an escalating, capped
    exponential backoff. Pure + deterministic so the backoff curve is unit-testable without real sleeps."""
    if failures <= 0:
        return interval_seconds
    return float(min(interval_seconds * 2 ** min(failures, BACKOFF_EXP_CAP), MAX_BACKOFF_SECONDS))


async def cleanup_expired_login_codes(session_factory: async_sessionmaker[AsyncSession] = async_session) -> int:
    """Delete expired login codes (SEC7: `/generate-code` is unauthenticated → unbounded row growth).

    Codes are otherwise only pruned lazily on a matching verify/claim; a periodic sweep bounds the table.
    Returns the number of rows deleted.
    """
    async with session_factory() as db:
        result = await db.execute(delete(LoginCode).where(LoginCode.expires_at < utcnow()))
        await db.commit()
        deleted = dml_rowcount(result)
        if deleted:
            logger.info("cleaned up %d expired login codes", deleted)
        return deleted


async def purge_analytics_events(session_factory: async_sessionmaker[AsyncSession] = async_session) -> int:
    """Enforce the ADR-021 analytics retention window. Returns the number of rows removed.

    Mandatory, not cosmetic: the event log is the one table in this system that grows with TRAFFIC rather than
    with content, and the current store is SQLite. Without a sweep the measurement eventually becomes the
    outage it was meant to detect.
    """
    async with session_factory() as db:
        removed = await analytics.purge_expired(db)
        await db.commit()
        return removed


async def purge_gate_intents(session_factory: async_sessionmaker[AsyncSession] = async_session) -> int:
    """Drop gate intents past their TTL (ADR-023 #6/#7). Returns the number removed.

    A viewer who is blocked and never joins leaves a row behind, so this grows with FAILED conversions —
    exactly the traffic that scales fastest when a campaign underperforms. Same reasoning as the analytics
    sweep: SQLite on a single box until ~10K users, so nothing may grow unbounded.
    """
    async with session_factory() as db:
        return await gate_intent.purge_expired(db)


async def _run_periodic(
    name: str, job: Callable[[], Awaitable[object]], interval_seconds: float, stop: asyncio.Event
) -> None:
    """Run `job()` every `interval_seconds` until `stop` is set; isolate per-run exceptions.

    Self-healing: consecutive failures escalate the wait (capped exponential backoff) and collapse the log — a
    full traceback only on the FIRST failure, then a one-line "job X failing (n consecutive): <exc>" — so a
    persistent fault stops spamming identical tracebacks and stops hammering the broken dependency. The first
    success resets both the backoff and the log to normal (happy path is unchanged: success → normal interval).
    """
    failures = 0
    while not stop.is_set():
        try:
            await job()
            failures = 0
        except Exception as exc:
            failures += 1
            if failures == 1:
                logger.exception("background job %s failed", name)
            else:
                logger.warning("background job %s failing (%d consecutive): %s", name, failures, exc)
        try:
            # sleep for the (backed-off) interval, but wake immediately on shutdown
            await asyncio.wait_for(stop.wait(), timeout=_backoff_delay(interval_seconds, failures))
        except TimeoutError:
            pass


class BackgroundWorkers:
    """Owns the running periodic tasks; start() from lifespan startup, stop() from shutdown."""

    def __init__(self) -> None:
        self._stop = asyncio.Event()
        self._tasks: list[asyncio.Task[None]] = []

    def start(self, jobs: Iterable[tuple[str, Callable[[], Awaitable[object]], float]]) -> None:
        """jobs: iterable of (name, job_coro_factory, interval_seconds)."""
        self._stop = asyncio.Event()
        for name, job, interval in jobs:
            self._tasks.append(
                asyncio.create_task(_run_periodic(name, job, interval, self._stop), name=f"worker:{name}")
            )
        logger.info("started %d background workers", len(self._tasks))

    async def stop(self) -> None:
        self._stop.set()
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        logger.info("background workers stopped")


# The platform's registered periodic jobs. (name, job, interval_seconds)
DEFAULT_JOBS: list[tuple[str, Callable[[], Awaitable[object]], float]] = [
    ("login_code_cleanup", cleanup_expired_login_codes, 300.0),  # every 5 minutes
    ("notification_jobs", drain_notification_jobs, 10.0),  # drain the durable notify/broadcast queue every 10s
    # Hourly is plenty: the window is measured in days, and a sweep that runs too often just burns I/O.
    ("analytics_retention", purge_analytics_events, 3600.0),
    # Same cadence and same reason as analytics: the TTL is 24h, so hourly is ample.
    ("gate_intent_retention", purge_gate_intents, 3600.0),
]
