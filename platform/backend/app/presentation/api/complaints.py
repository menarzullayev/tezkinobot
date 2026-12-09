"""Notice-and-takedown — public complaint submit + admin review/takedown (ADR-013 Faza 2 / BUSINESS.md §18.9).

The legal safety valve for the auto-published AsilMedia proxy catalog. Two routers live here:

- ``router`` (public, prefix ``/complaints``): ``POST /api/complaints`` lets anyone report a film by its public
  ``numeric_id``. Anonymous is allowed (``reporter_ref`` optional). Rate-limited (slowapi, 10/min per IP) to bound
  spam. The ack is CONSTANT — it never reveals whether the film exists (any ``numeric_id`` is accepted).

- ``admin_router`` (prefix ``/admin/complaints``, ``require_admin`` fail-closed): admins list/filter complaints and
  action one. The takedown itself crosses stores — the complaint + PublicTitle live in the PLATFORM store
  (``get_db``); the film (``MediaContent``) lives in the SEPARATE core store (``get_core_db``), reached ONLY via the
  core write layer (``set_published`` / ``delete_content``, ADR-006 — no business logic here, and core is never
  modified). "Film already gone" is handled gracefully: the complaint is still marked.

Read/action DTOs use ``extra="forbid"`` (mass-assignment defense) + ``from_attributes`` projections; timestamps are
naive UTC (``utcnow``) to match the platform schema.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from core.db.queries.admin_queries import delete_content, set_published
from core.db.queries.media_queries import get_media_content_by_numeric_id
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from slowapi import Limiter
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.presentation.api.deps.admin_auth import require_admin
from app.client_ip import client_ip_key
from app.infrastructure.core_store import get_core_db
from app.infrastructure.database import get_db
from app.infrastructure.models import Complaint
from app.modules.access_entitlement.infrastructure.public_titles import get_public_title_for_admin
from app.time_utils import utcnow

# Per-endpoint limiter instance (same pattern as routers/auth.py). Enforcement is bound to THIS instance, so it
# throttles standalone regardless of app.state; the app still registers the RateLimitExceeded handler for the 429.
limiter = Limiter(key_func=client_ip_key)

router = APIRouter(prefix="/complaints", tags=["Complaints"])
admin_router = APIRouter(prefix="/admin/complaints", tags=["Admin"], dependencies=[Depends(require_admin)])


# ----------------------------------------------------------------------------- DTOs


class ComplaintCreate(BaseModel):
    """Public submit body. ``extra="forbid"`` blocks unknown/privileged fields (e.g. a caller trying to set
    ``status``/``action_taken``). ``reason`` is bounded to the column width so an over-length value is a clean 422,
    not a green-on-SQLite / broken-on-Postgres INSERT."""

    model_config = ConfigDict(extra="forbid")

    numeric_id: int
    reason: str = Field(min_length=1, max_length=500)
    reporter_ref: int | None = None  # Telegram id; None = anonymous report


class ComplaintAck(BaseModel):
    """Constant acknowledgement — deliberately reveals nothing about whether the film exists."""

    status: str = "received"


class ComplaintRead(BaseModel):
    """Admin read projection (never the ORM object)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    numeric_id: int
    reason: str
    reporter_ref: int | None = None
    status: str
    action_taken: str | None = None
    created_at: datetime
    reviewed_at: datetime | None = None


class ComplaintListItem(ComplaintRead):
    """List row = the complaint + how many complaints total target the same film (numeric_id)."""

    film_complaint_count: int


class ComplaintActionRequest(BaseModel):
    """Admin disposition. ``hide`` -> unpublish the film; ``delete`` -> remove it; ``dismiss`` -> no content change."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["hide", "delete", "dismiss"]


# ----------------------------------------------------------------------------- public submit


@router.post("", response_model=ComplaintAck)
@limiter.limit("10/minute")  # unauthenticated endpoint — bound spam / row-growth (like routers/auth.py)
async def submit_complaint(
    request: Request,  # required by the rate limiter
    payload: ComplaintCreate,
    db: AsyncSession = Depends(get_db),
) -> ComplaintAck:
    """Record a report against a film (status ``open``). Anonymous allowed. Accepts ANY numeric_id and returns a
    constant ack so it never leaks whether the film exists."""
    reason = payload.reason.strip()
    if not reason:
        raise HTTPException(status_code=400, detail="reason must not be blank")

    complaint = Complaint(
        numeric_id=payload.numeric_id, reason=reason, reporter_ref=payload.reporter_ref, status="open"
    )
    db.add(complaint)
    await db.commit()
    return ComplaintAck()


# ----------------------------------------------------------------------------- admin: list


@admin_router.get("", response_model=list[ComplaintListItem])
async def list_complaints(
    status: str | None = Query(None, description="Filter by status: open | dismissed | actioned"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0, le=100_000),
    db: AsyncSession = Depends(get_db),
) -> list[ComplaintListItem]:
    """List complaints newest-first, optionally filtered by status, with a per-film complaint count. The correlated
    subquery counts siblings sharing the same ``numeric_id`` (one round-trip, no N+1)."""
    sibling = aliased(Complaint)
    film_complaint_count = (
        select(func.count(sibling.id))
        .where(sibling.numeric_id == Complaint.numeric_id)
        .correlate(Complaint)
        .scalar_subquery()
    )
    stmt = select(Complaint, film_complaint_count.label("film_complaint_count"))
    if status is not None:
        stmt = stmt.where(Complaint.status == status)
    # id desc as a stable tiebreaker so equal created_at instants (fast test inserts) still page deterministically.
    stmt = stmt.order_by(Complaint.created_at.desc(), Complaint.id.desc()).limit(limit).offset(offset)

    rows = (await db.execute(stmt)).all()
    return [
        ComplaintListItem(**ComplaintRead.model_validate(c).model_dump(), film_complaint_count=count)
        for c, count in rows
    ]


# ----------------------------------------------------------------------------- admin: action (takedown)


@admin_router.post("/{complaint_id}/action", response_model=ComplaintRead)
async def action_complaint(
    complaint_id: int,
    payload: ComplaintActionRequest,
    db: AsyncSession = Depends(get_db),
    core_db: AsyncSession = Depends(get_core_db),
) -> ComplaintRead:
    """Review a complaint. Unknown id -> 404. ``dismiss`` closes it with no content change; ``hide``/``delete`` reach
    the CORE write layer (resolve numeric_id -> content id, then set_published(False) / delete_content). A film that is
    already gone still marks the complaint (graceful)."""
    complaint = await db.get(Complaint, complaint_id)
    if complaint is None:
        raise HTTPException(status_code=404, detail="Complaint not found")

    now = utcnow()

    if payload.action == "dismiss":
        complaint.status = "dismissed"
        complaint.reviewed_at = now
        await db.commit()
        await db.refresh(complaint)
        return ComplaintRead.model_validate(complaint)

    # hide / delete: look the film up in the SEPARATE core store by its public numeric_id (drafts included, so a
    # previously-hidden film can still be escalated to delete). None => already gone; we still record the disposition.
    content = await get_media_content_by_numeric_id(core_db, complaint.numeric_id, include_unpublished=True)

    if payload.action == "hide":
        if content is not None:
            await set_published(core_db, content.id, False)
            await core_db.commit()
            # Legal takedown: unpublishing from BROWSE is NOT enough — the film stays directly streamable via
            # POST /v1/ticket → GET /v1/play. Suspend SERVING too by flipping the matching PublicTitle's
            # is_active off (A1 bridge: tezkino_id == custom_code, unfiltered lookup so this is idempotent even
            # if the row was already suspended). Persisted by the final `db.commit()` below.
            if content.custom_code:
                public_title = await get_public_title_for_admin(db, content.custom_code)
                if public_title is not None:
                    public_title.is_active = False
        complaint.action_taken = "hidden"
    else:  # delete
        if content is not None:
            # Capture the serving key BEFORE delete: the A1 bridge (ADR-012) links a film to its PublicTitle via
            # custom_code == tezkino_id. Removing the MediaContent alone would still leave a directly-streamable
            # PublicTitle row, so we drop it too — a full takedown closes the /v1/play hole. Unfiltered lookup so
            # a row a prior `hide` already suspended (is_active=False) is still found and removed (no orphan).
            custom_code = content.custom_code
            await delete_content(core_db, content.id)
            await core_db.commit()
            if custom_code:
                public_title = await get_public_title_for_admin(db, custom_code)
                if public_title is not None:
                    await db.delete(public_title)
        complaint.action_taken = "deleted"

    complaint.status = "actioned"
    complaint.reviewed_at = now
    await db.commit()
    await db.refresh(complaint)
    return ComplaintRead.model_validate(complaint)
