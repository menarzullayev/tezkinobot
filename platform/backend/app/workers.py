"""Background workers — lightweight in-process periodic tasks (no Celery/APScheduler; YAGNI).

Each job runs on its own asyncio loop at a fixed interval, is exception-isolated (one failure never kills the
loop), and is cancelled cleanly on shutdown. Started/stopped from the app lifespan. When the workload outgrows
in-process scheduling (multiple replicas, heavy jobs), promote to a dedicated worker process.
"""

import asyncio
import logging

from sqlalchemy import delete

from .database import async_session
from .models import LoginCode
from .time_utils import utcnow

logger = logging.getLogger("tezkino.workers")


async def cleanup_expired_login_codes(session_factory=async_session) -> int:
    """Delete expired login codes (SEC7: `/generate-code` is unauthenticated → unbounded row growth).

    Codes are otherwise only pruned lazily on a matching verify/claim; a periodic sweep bounds the table.
    Returns the number of rows deleted.
    """
    async with session_factory() as db:
        result = await db.execute(delete(LoginCode).where(LoginCode.expires_at < utcnow()))
        await db.commit()
        deleted = result.rowcount or 0
        if deleted:
            logger.info("cleaned up %d expired login codes", deleted)
        return deleted


async def _run_periodic(name: str, job, interval_seconds: float, stop: asyncio.Event) -> None:
    """Run `job()` every `interval_seconds` until `stop` is set; isolate per-run exceptions."""
    while not stop.is_set():
        try:
            await job()
        except Exception:
            logger.exception("background job %s failed", name)
        try:
            # sleep for the interval, but wake immediately on shutdown
            await asyncio.wait_for(stop.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError:
            pass


class BackgroundWorkers:
    """Owns the running periodic tasks; start() from lifespan startup, stop() from shutdown."""

    def __init__(self) -> None:
        self._stop = asyncio.Event()
        self._tasks: list[asyncio.Task] = []

    def start(self, jobs) -> None:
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
DEFAULT_JOBS = [
    ("login_code_cleanup", cleanup_expired_login_codes, 300.0),  # every 5 minutes
]
