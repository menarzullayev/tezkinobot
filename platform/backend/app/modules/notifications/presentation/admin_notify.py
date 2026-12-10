"""EP-4 — admin notification triggers. ADMIN_TOKEN-gated (require_admin, fail-closed).

Two ops actions:
  * POST /admin/notify/new-content/{content_id} — notify new-content subscribers about a freshly published
    title (deduped per user, so re-running never double-sends). `dry_run` reports the recipient/dedup counts
    without sending.
  * POST /admin/notify/broadcast — send a message to an opted-in segment (default: promos), deduped by text.

Durability (reliability quick-win #4): a REAL send (`dry_run=False`) is no longer run inline over the HTTP
request — which has a timeout ceiling and is lost if the process crashes mid-broadcast. Instead the endpoint
ENQUEUES a durable `NotificationJob` row (fast) and returns `{"status": "enqueued", "job_id": ...}`; a background
worker (`app.modules.notifications.infrastructure.jobs.drain_notification_jobs`) delivers it restart-safely. A `dry_run` request stays
SYNCHRONOUS (it's a side-effect-free preview of recipient/dedup counts, so it needs no durability) and still
returns the counts inline — preserving that contract.

Delivery is best-effort via the bot; with the bot offline the engine still computes recipients/dedup and simply
skips sending (safe without live credentials).
"""

from core.db.models.media import MediaContent
from core.schemas.content import MediaContentRead
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.presentation.api.deps.admin_auth import require_admin
from app.infrastructure.core_store import get_core_db
from app.infrastructure.database import get_db
from app.modules.notifications.infrastructure.jobs import enqueue_job
from app.modules.notifications.domain.policy import PREF_FIELDS
from app.modules.notifications.infrastructure.service import broadcast, notify_new_content, run_reminders

router = APIRouter(prefix="/admin/notify", tags=["Admin"], dependencies=[Depends(require_admin)])


class BroadcastBody(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000)
    category: str = Field(default="promos")
    dry_run: bool = False


@router.post("/new-content/{content_id}", response_model=None)
async def admin_notify_new_content(
    content_id: int = Path(..., ge=1),
    dry_run: bool = False,
    db: AsyncSession = Depends(get_db),
    core_db: AsyncSession = Depends(get_core_db),
) -> dict[str, Any]:

    # Resolve the title now (fast) so the 404 contract is preserved synchronously before we enqueue anything.
    mc = await core_db.get(MediaContent, content_id)
    if mc is None:
        raise HTTPException(status_code=404, detail={"error": "content_not_found"})
    dto = MediaContentRead.model_validate(mc)
    if dry_run:  # preview only → run inline and return recipient/dedup counts
        return await notify_new_content(
            db,
            title=dto.title,
            numeric_id=dto.numeric_id,
            custom_code=dto.custom_code,
            content_type=dto.content_type,
            dry_run=True,
        )
    job_id = await enqueue_job(
        db,
        "new_content",
        {
            "title": dto.title,
            "numeric_id": dto.numeric_id,
            "custom_code": dto.custom_code,
            "content_type": dto.content_type,
        },
    )
    return {"status": "enqueued", "job_id": job_id, "kind": "new_content"}


@router.post("/broadcast", response_model=None)
async def admin_broadcast(body: BroadcastBody, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:

    if body.category not in PREF_FIELDS:
        raise HTTPException(status_code=400, detail={"error": "bad_category"})
    if body.dry_run:  # preview only → run inline and return recipient/dedup counts
        return await broadcast(db, body.text, category=body.category, dry_run=True)
    job_id = await enqueue_job(db, "broadcast", {"text": body.text, "category": body.category})
    return {"status": "enqueued", "job_id": job_id, "kind": "broadcast"}


@router.post("/run-reminders", response_model=None)
async def admin_run_reminders(
    stale_days: int = 3,
    dry_run: bool = False,
    db: AsyncSession = Depends(get_db),
    core_db: AsyncSession = Depends(get_core_db),
) -> dict[str, Any]:
    """Send continue-watching reminders to stale, opted-in, not-yet-reminded users. Callable by cron or ad-hoc.
    A real run enqueues a durable job (crash-safe); `dry_run` reports the candidate counts inline."""
    if dry_run:  # preview only → run inline (cross-store scan, no sends) and return counts
        return await run_reminders(core_db, db, stale_days=stale_days, dry_run=True)
    job_id = await enqueue_job(db, "reminders", {"stale_days": stale_days})
    return {"status": "enqueued", "job_id": job_id, "kind": "reminders"}
