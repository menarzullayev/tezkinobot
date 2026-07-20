"""Funnel measurement (ADR-021) — server-side event recording + retention.

Two rules govern everything here, both from the ADR:

1. **A measurement failure must never become a product failure.** Recording is best-effort: any error is
   swallowed and logged. A broken analytics write must not 500 a ticket request. This is the same fail-soft
   posture as `probe_storage_channel`.
2. **The write is isolated in a SAVEPOINT.** Without it, a failed INSERT poisons the caller's async session
   (the next statement raises `PendingRollbackError`) and a *measurement* bug takes down the *gate*. This
   repository already learned that the hard way in `notifications._mark_sent`.

Event names are dotted so a prefix scan groups a family: `ticket.*`, `gate.*`, `play.*`, `promo.*`, `grant.*`.
"""

from __future__ import annotations

import json
import logging
from datetime import timedelta
from typing import Any, Optional

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .models import AnalyticsEvent
from .time_utils import utcnow

logger = logging.getLogger(__name__)
settings = get_settings()

# ── event names (single source; keep dotted + stable, they are query keys) ────────────────────────────
EVT_TICKET_REQUESTED = "ticket.requested"
EVT_TICKET_ISSUED = "ticket.issued"
EVT_GATE_DENIED = "gate.denied"
EVT_PLAY_STARTED = "play.started"
EVT_PROMO_REDEEMED = "promo.redeemed"
EVT_GRANT_CREATED = "grant.created"
# ADR-023 #16: a search that found nothing, turned into a demand signal. The single most useful thing a miss
# can produce — it says what to license next, in the viewer's own words.
EVT_FILM_REQUESTED = "film.requested"
# ADR-024: a reel code was typed. `props.platform` is the attribution — which channel drove this viewer.
EVT_CODE_ENTRY = "code.entry"

# Props are a small JSON blob, not an audit log — cap it so a pathological caller cannot bloat the row.
_MAX_PROPS_CHARS = 2000


def _encode_props(props: dict[str, Any]) -> str:
    """JSON-encode event props, defensively. Never raises — a bad payload degrades to an empty object."""
    if not props:
        return "{}"
    try:
        encoded = json.dumps(props, ensure_ascii=False, default=str, separators=(",", ":"))
    except Exception:  # noqa: BLE001 — measurement must not raise into the caller
        logger.debug("analytics: props not serialisable", exc_info=True)
        return "{}"
    if len(encoded) > _MAX_PROPS_CHARS:
        logger.debug("analytics: props truncated (%d chars)", len(encoded))
        return json.dumps({"_truncated": True}, separators=(",", ":"))
    return encoded


async def record(
    db: Optional[AsyncSession],
    name: str,
    *,
    user_ref: Optional[int] = None,
    content_ref: Optional[str] = None,
    **props: Any,
) -> bool:
    """Record one funnel event. Returns True if it landed; NEVER raises.

    `db` may be None (unit tests calling a handler without an injected session) → no-op.

    **This COMMITS.** A flush alone is not enough: the request handlers that emit these events (e.g.
    `create_ticket`) run read-only sessions that nobody commits, so a flushed-only row is rolled back at
    session close and the event silently vanishes — under-counting, which is worse than not measuring at all
    because it looks like data. Committing is safe at these call sites precisely because the surrounding
    session is read-only; do NOT call this on a session that carries writes the caller has not decided to
    commit yet.
    """
    if db is None or not settings.analytics_enabled:
        return False
    try:
        async with db.begin_nested():  # SAVEPOINT — a failure here must not poison the caller's session
            db.add(
                AnalyticsEvent(
                    name=name,
                    user_ref=user_ref,
                    content_ref=content_ref,
                    props=_encode_props(props),
                )
            )
            await db.flush()
        await db.commit()
        return True
    except Exception:  # noqa: BLE001 — a measurement failure is never a product failure (ADR-021)
        logger.warning("analytics: failed to record %r (ignored)", name, exc_info=True)
        return False


async def purge_expired(db: AsyncSession, *, retention_days: Optional[int] = None) -> int:
    """Delete events older than the retention window. Returns the number removed.

    ADR-021 requires this: the current store is SQLite and an unbounded event table is the one way this
    measurement could itself become an outage. Runs from the background worker loop.
    """
    days = retention_days if retention_days is not None else settings.analytics_retention_days
    if days <= 0:
        return 0  # retention disabled
    cutoff = utcnow() - timedelta(days=days)
    result = await db.execute(delete(AnalyticsEvent).where(AnalyticsEvent.created_at < cutoff))
    removed = int(result.rowcount or 0)
    if removed:
        logger.info("analytics: purged %d events older than %d days", removed, days)
    return removed


async def deny_breakdown(db: AsyncSession, *, hours: int = 24) -> dict[str, int]:
    """Gate denials in the last `hours`, grouped by `required_action`.

    This is the funnel's most actionable number: `login` means a browser dead end (nobody can ever satisfy it
    there), `join_channel` means the gate is doing its job and the viewer is one tap from converting. Mixing
    them into a single "denied" count hides which of the two is happening.

    Counted in PYTHON rather than with a JSON operator on purpose: `json_extract` is SQLite syntax and
    `->>` is Postgres syntax, and core/platform must behave identically on both (ADR-004/006). The window is
    bounded by retention, so the row set stays small.
    """
    since = utcnow() - timedelta(hours=hours)
    rows = await db.execute(
        select(AnalyticsEvent.props).where(AnalyticsEvent.name == EVT_GATE_DENIED, AnalyticsEvent.created_at >= since)
    )
    out: dict[str, int] = {}
    for (props,) in rows.all():
        try:
            action = (json.loads(props) or {}).get("required_action") or "unknown"
        except Exception:  # noqa: BLE001 — a malformed row must not break the panel
            action = "unknown"
        out[str(action)] = out.get(str(action), 0) + 1
    return out


async def platform_breakdown(db: AsyncSession, *, hours: int = 24) -> dict[str, int]:
    """Reel-code entries in the last `hours`, grouped by platform — the payoff of per-platform codes (ADR-024).

    This is the number the whole scheme exists to produce: which acquisition channel actually drives viewers.
    Counted in Python for the same dialect-portability reason as `deny_breakdown` (no json_extract / ->>).
    """
    since = utcnow() - timedelta(hours=hours)
    rows = await db.execute(
        select(AnalyticsEvent.props).where(AnalyticsEvent.name == EVT_CODE_ENTRY, AnalyticsEvent.created_at >= since)
    )
    out: dict[str, int] = {}
    for (props,) in rows.all():
        try:
            platform = (json.loads(props) or {}).get("platform") or "unknown"
        except Exception:  # noqa: BLE001 — a malformed row must not break the panel
            platform = "unknown"
        out[str(platform)] = out.get(str(platform), 0) + 1
    return out


async def funnel_counts(db: AsyncSession, *, hours: int = 24) -> dict[str, int]:
    """Event counts in the last `hours`, keyed by event name. Powers the /getme metrics panel."""
    since = utcnow() - timedelta(hours=hours)
    rows = await db.execute(
        select(AnalyticsEvent.name, func.count(AnalyticsEvent.id))
        .where(AnalyticsEvent.created_at >= since)
        .group_by(AnalyticsEvent.name)
    )
    return {name: int(count) for name, count in rows.all()}
