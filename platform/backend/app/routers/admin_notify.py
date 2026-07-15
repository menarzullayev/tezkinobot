"""EP-4 — admin notification triggers. ADMIN_TOKEN-gated (require_admin, fail-closed).

Two ops actions:
  * POST /admin/notify/new-content/{content_id} — notify new-content subscribers about a freshly published
    title (deduped per user, so re-running never double-sends). `dry_run` reports the recipient/dedup counts
    without sending.
  * POST /admin/notify/broadcast — send a message to an opted-in segment (default: promos), deduped by text.

Delivery is best-effort via the bot; with the bot offline the engine still computes recipients/dedup and simply
skips sending (safe without live credentials).
"""

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..admin_auth import require_admin
from ..core_store import get_core_db
from ..database import get_db
from ..notifications import PREF_FIELDS, broadcast, notify_new_content, run_reminders
from core.db.models.media import MediaContent
from core.schemas.content import MediaContentRead

router = APIRouter(prefix="/admin/notify", tags=["Admin"], dependencies=[Depends(require_admin)])


class BroadcastBody(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000)
    category: str = Field(default="promos")
    dry_run: bool = False


@router.post("/new-content/{content_id}")
async def admin_notify_new_content(
    content_id: int = Path(..., ge=1),
    dry_run: bool = False,
    db: AsyncSession = Depends(get_db),
    core_db: AsyncSession = Depends(get_core_db),
):
    mc = await core_db.get(MediaContent, content_id)
    if mc is None:
        raise HTTPException(status_code=404, detail={"error": "content_not_found"})
    dto = MediaContentRead.model_validate(mc)
    return await notify_new_content(
        db,
        title=dto.title,
        numeric_id=dto.numeric_id,
        custom_code=dto.custom_code,
        content_type=dto.content_type,
        dry_run=dry_run,
    )


@router.post("/broadcast")
async def admin_broadcast(body: BroadcastBody, db: AsyncSession = Depends(get_db)):
    if body.category not in PREF_FIELDS:
        raise HTTPException(status_code=400, detail={"error": "bad_category"})
    return await broadcast(db, body.text, category=body.category, dry_run=body.dry_run)


@router.post("/run-reminders")
async def admin_run_reminders(
    stale_days: int = 3,
    dry_run: bool = False,
    db: AsyncSession = Depends(get_db),
    core_db: AsyncSession = Depends(get_core_db),
):
    """Send continue-watching reminders to stale, opted-in, not-yet-reminded users. Callable by cron or ad-hoc."""
    return await run_reminders(core_db, db, stale_days=stale_days, dry_run=dry_run)
