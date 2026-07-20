"""Metrics section (id="metrics") — the console's business pulse: funnel · revenue · delivery · catalog · complaints.

Read-only (no actions → no router). Five cheap COUNT/aggregate probes against the PLATFORM store, each degrading
INDEPENDENTLY (a failing or missing table renders an "unavailable" line, never blanks or crashes the panel):

* #9  24h funnel snapshot   — new users · active (24h) · promo redemptions today · login-code claims today.
* #10 revenue + entitlement — SUM(paid) split film/premium · active EntitlementGrant count.
* #11 notification-queue    — GROUP BY status over notification_jobs + newest failed error.
* #12 catalog serving mix   — public_titles by source_type · takedowns (is_active=False) · free_public vs gated.
* #13 open-complaints gauge — COUNT(open) + age of the oldest (⚠️ when non-empty).

The headline is a compact one-line verdict (active users · revenue · queue-ok). Grouped detail follows; the heavy /
raw rows (per-source catalog split, newest failed error) live inside a collapsed >>> expandable blockquote. Every
figure is display-only — this section surfaces existing ledger/funnel state, it never adds a revenue-affecting
affordance (that would be a PO-gate surface; #9/#10/#13 are marked ⚠️ display-only in the build brief).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from ....database import async_session
from ....models import (
    Complaint,
    EntitlementGrant,
    LoginCode,
    NotificationJob,
    PublicTitle,
    Transaction,
    User,
)
from .... import analytics
from ....promo import PromoRedemption
from ....time_utils import utcnow
from ...i18n import t
from ...markup import md_escape
from .base import PanelContext, Section, register

logger = logging.getLogger("tezkino.tgbot.admin")

# The section reads the PLATFORM store; the sessionmaker is a module-level default so a test can inject a SQLite one
# (each probe calls ``_sessionmaker()`` — never the global directly — so overriding this rebinds every probe).
_sessionmaker: async_sessionmaker[Any] = async_session

# The funnel/complaint "recent" window. 24h per the brief (#9 is a 24h snapshot).
_WINDOW = timedelta(hours=24)


def _unavailable(key: str) -> str:
    """A single localized "unavailable" line for a probe that errored / found no table — never blank, never a crash."""
    return t(key)


# ─────────────────────────────── #9 24h funnel snapshot (⚠️ display-only) ───────────────────────────────


async def _funnel() -> str:
    """New users · active (24h) · promo redemptions today · login-code claims today — one compact block.

    ``User.created_at`` (new) + ``User.last_active`` (active) are the funnel's entry + engagement signals;
    ``PromoRedemption.redeemed_at`` and ``LoginCode.created_at`` are the discovery + cross-device-auth events. All
    four are cheap ``COUNT`` over an indexed timestamp within the 24h window. Degrades to an "unavailable" line.
    """
    try:
        since = utcnow() - _WINDOW
        async with _sessionmaker() as db:
            new_users = await db.scalar(select(func.count()).select_from(User).where(User.created_at >= since))
            active = await db.scalar(select(func.count()).select_from(User).where(User.last_active >= since))
            promos = await db.scalar(
                select(func.count()).select_from(PromoRedemption).where(PromoRedemption.redeemed_at >= since)
            )
            logins = await db.scalar(select(func.count()).select_from(LoginCode).where(LoginCode.created_at >= since))
        return t(
            "getme.metrics.funnel",
            new=int(new_users or 0),
            active=int(active or 0),
            promos=int(promos or 0),
            logins=int(logins or 0),
        )
    except Exception:  # noqa: BLE001 — a probe must degrade, never crash the panel
        logger.debug("getme metrics: funnel probe failed", exc_info=True)
        return _unavailable("getme.metrics.funnel_unavailable")


# ─────────────────────────────── #9b watch-gate conversion (ADR-021 event log) ───────────────────────────────


async def _watch_gate() -> tuple[str, str]:
    """Ticket issued vs gate denied in 24h, plus WHY the denials happened. Returns (summary, detail).

    This is the number the whole funnel turns on and the reason ADR-021 exists: §18.5 (film-open UX),
    §18.10 (exclusivity window) and pricing all need it. The counters above it (#9) measure people ARRIVING;
    this measures whether they got to WATCH.

    The deny split matters more than the total: `login` is a browser dead end nobody can satisfy there, while
    `join_channel` is the gate working as designed with the viewer one tap from converting. Reported as a pass
    rate over attempts, so it stays meaningful at any traffic level. Degrades to an "unavailable" line like
    every other probe — a measurement outage must never blank the panel.
    """
    try:
        async with _sessionmaker() as db:
            counts = await analytics.funnel_counts(db, hours=24)
            reasons = await analytics.deny_breakdown(db, hours=24)
        issued = int(counts.get(analytics.EVT_TICKET_ISSUED, 0))
        denied = int(counts.get(analytics.EVT_GATE_DENIED, 0))
        attempts = issued + denied
        rate = round(issued * 100 / attempts) if attempts else 0
        summary = t("getme.metrics.watchgate", issued=issued, denied=denied, rate=rate)
        if not reasons:
            return summary, ""
        # Most common reason first — that is the one worth acting on.
        parts = ", ".join(f"{k} {v}" for k, v in sorted(reasons.items(), key=lambda kv: -kv[1]))
        return summary, t("getme.metrics.watchgate_detail", reasons=md_escape(parts))
    except Exception:  # noqa: BLE001 — a probe must degrade, never crash the panel
        logger.debug("getme metrics: watch-gate probe failed", exc_info=True)
        return _unavailable("getme.metrics.watchgate_unavailable"), ""


async def _attribution() -> str:
    """Reel-code entries in 24h grouped by platform — which channel drives viewers (ADR-024).

    The payoff of per-platform codes: a bare "N arrivals" number can't tell Instagram from TikTok, this can.
    Degrades to an "unavailable" line like every other probe.
    """
    try:
        async with _sessionmaker() as db:
            by_platform = await analytics.platform_breakdown(db, hours=24)
        if not by_platform:
            return t("getme.metrics.attribution_empty")
        parts = ", ".join(f"{k} {v}" for k, v in sorted(by_platform.items(), key=lambda kv: -kv[1]))
        return t("getme.metrics.attribution", breakdown=md_escape(parts))
    except Exception:  # noqa: BLE001 — a probe must degrade, never crash the panel
        logger.debug("getme metrics: attribution probe failed", exc_info=True)
        return _unavailable("getme.metrics.attribution_unavailable")


# ─────────────────────────────── #10 revenue + entitlement ledger (⚠️ display-only) ───────────────────────────────


async def _revenue() -> tuple[str, str]:
    """Paid revenue (film vs premium) + active EntitlementGrant count. Returns (summary_line, detail_blockquote_line).

    ``SUM(Transaction.amount_minor) WHERE status='paid'`` grouped by ``scope`` (film|premium); an active grant is one
    with ``expires_at IS NULL`` (perpetual PPV) OR ``expires_at > now`` (a live subscription window). Amounts are in
    the smallest currency unit (Stars = whole XTR); we surface the raw minor total + the paid-transaction count and
    do NOT convert currency (mixed XTR/UZS would be meaningless to sum) — it is a display-only ledger pulse.
    """
    try:
        async with _sessionmaker() as db:
            rows = (
                await db.execute(
                    select(Transaction.scope, func.count(), func.coalesce(func.sum(Transaction.amount_minor), 0))
                    .where(Transaction.status == "paid")
                    .group_by(Transaction.scope)
                )
            ).all()
            by_scope = {str(scope): (int(cnt), int(total)) for scope, cnt, total in rows}
            now = utcnow()
            active_grants = await db.scalar(
                select(func.count())
                .select_from(EntitlementGrant)
                .where((EntitlementGrant.expires_at.is_(None)) | (EntitlementGrant.expires_at > now))
            )
        film_cnt, film_sum = by_scope.get("film", (0, 0))
        prem_cnt, prem_sum = by_scope.get("premium", (0, 0))
        total_minor = film_sum + prem_sum
        total_cnt = film_cnt + prem_cnt
        summary = t("getme.metrics.revenue", total=total_minor, paid=total_cnt, grants=int(active_grants or 0))
        detail = t(
            "getme.metrics.revenue_split",
            film_sum=film_sum,
            film_cnt=film_cnt,
            prem_sum=prem_sum,
            prem_cnt=prem_cnt,
        )
        return summary, detail
    except Exception:  # noqa: BLE001
        logger.debug("getme metrics: revenue probe failed", exc_info=True)
        return _unavailable("getme.metrics.revenue_unavailable"), ""


# ─────────────────────────────── #11 notification-queue delivery health ───────────────────────────────


async def _queue() -> tuple[str, str, bool]:
    """GROUP BY status over notification_jobs + the newest failed job's error. Returns (line, detail_line, ok).

    ``ok`` is False when any job is ``failed`` — surfaced in the headline so a stuck queue is visible without opening
    the section. The newest failed ``error`` (truncated, md_escaped) goes in the collapsed blockquote so a stack of
    failures does not blow up the one-screen body.
    """
    try:
        async with _sessionmaker() as db:
            rows = (
                await db.execute(select(NotificationJob.status, func.count()).group_by(NotificationJob.status))
            ).all()
            counts = {str(status): int(cnt) for status, cnt in rows}
            failed = counts.get("failed", 0)
            newest_error = ""
            if failed:
                newest_error = (
                    await db.scalar(
                        select(NotificationJob.error)
                        .where(NotificationJob.status == "failed")
                        .order_by(NotificationJob.id.desc())
                        .limit(1)
                    )
                    or ""
                )
        line = t(
            "getme.metrics.queue",
            pending=counts.get("pending", 0),
            running=counts.get("running", 0),
            done=counts.get("done", 0),
            failed=failed,
        )
        detail = ""
        if failed and newest_error:
            clipped = newest_error.strip().replace("\n", " ")[:160]
            detail = t("getme.metrics.queue_error", error=md_escape(clipped))
        return line, detail, failed == 0
    except Exception:  # noqa: BLE001
        logger.debug("getme metrics: queue probe failed", exc_info=True)
        return _unavailable("getme.metrics.queue_unavailable"), "", True


# ─────────────────────────────── #12 catalog serving mix ───────────────────────────────


async def _catalog() -> tuple[str, str]:
    """public_titles by source_type + takedowns (is_active=False) + free_public vs gated. Returns (line, detail_line).

    The summary line is the active-serving total; the collapsed blockquote carries the per-source breakdown
    (telegram / proxy / youtube_embed), the takedown count, and the access-policy split (``free_public`` vs anything
    gated) — the heavy rows that would clutter the one-screen body.
    """
    try:
        async with _sessionmaker() as db:
            total = await db.scalar(select(func.count()).select_from(PublicTitle))
            active = await db.scalar(
                select(func.count()).select_from(PublicTitle).where(PublicTitle.is_active.is_(True))
            )
            takedowns = await db.scalar(
                select(func.count()).select_from(PublicTitle).where(PublicTitle.is_active.is_(False))
            )
            src_rows = (
                await db.execute(select(PublicTitle.source_type, func.count()).group_by(PublicTitle.source_type))
            ).all()
            by_source = {str(src): int(cnt) for src, cnt in src_rows}
            free_public = await db.scalar(
                select(func.count()).select_from(PublicTitle).where(PublicTitle.access_policy == "free_public")
            )
        gated = int((total or 0) - (free_public or 0))
        line = t("getme.metrics.catalog", active=int(active or 0), takedowns=int(takedowns or 0))
        detail = t(
            "getme.metrics.catalog_mix",
            telegram=by_source.get("telegram", 0),
            proxy=by_source.get("proxy", 0),
            youtube=by_source.get("youtube_embed", 0),
            free=int(free_public or 0),
            gated=gated,
        )
        return line, detail
    except Exception:  # noqa: BLE001
        logger.debug("getme metrics: catalog probe failed", exc_info=True)
        return _unavailable("getme.metrics.catalog_unavailable"), ""


# ─────────────────────────────── #13 open-complaints gauge (⚠️ signal) ───────────────────────────────


async def _complaints() -> str:
    """COUNT(complaints WHERE status='open') + age of the oldest. ⚠️ when non-empty (a legal safety-valve signal).

    The Complaint model exists (ADR-013 Faza 2 / BUSINESS.md §18.9): ``status`` open|dismissed|actioned,
    ``created_at`` for the age of the oldest open report. Empty ⇒ a calm ✅ line. Degrades to an "unavailable" line.
    """
    try:
        async with _sessionmaker() as db:
            open_count = await db.scalar(select(func.count()).select_from(Complaint).where(Complaint.status == "open"))
            oldest = await db.scalar(select(func.min(Complaint.created_at)).where(Complaint.status == "open"))
        count = int(open_count or 0)
        if count == 0:
            return t("getme.metrics.complaints_clear")
        age_h = 0
        if oldest is not None:
            age_h = max(0, int((utcnow() - oldest).total_seconds() // 3600))
        return t("getme.metrics.complaints_open", count=count, age=age_h)
    except Exception:  # noqa: BLE001
        logger.debug("getme metrics: complaints probe failed", exc_info=True)
        return _unavailable("getme.metrics.complaints_unavailable")


# ─────────────────────────────── headline verdict ───────────────────────────────


def _headline(queue_ok: bool) -> str:
    """A compact one-line pulse verdict (✅/⚠️) derived from the probe results — the section's scannable headline.

    ⚠️ when the notification queue has a failed job (the one hard operational signal a metrics glance should catch);
    else ✅. The line stays terse — the numbers already live in the grouped detail below.
    """
    verdict = "✅" if queue_ok else "⚠️"
    return t("getme.metrics.headline", verdict=verdict)


async def render(ctx: PanelContext) -> str:
    """Metrics body: headline pulse + funnel · revenue · queue · catalog · complaints, heavy rows in a blockquote.

    All five probes run CONCURRENTLY (``asyncio.gather``) since they are independent reads; each degrades to its own
    "unavailable" line so one failing table never blanks the others. Author markup-dialect (``**bold**`` / `` `code` ``
    / ``>>> `` blockquote / emoji glyphs); the send boundary brands emoji + converts markup.
    """
    funnel, watchgate, attribution, revenue, queue, catalog, complaints = await asyncio.gather(
        _funnel(), _watch_gate(), _attribution(), _revenue(), _queue(), _catalog(), _complaints()
    )
    watchgate_line, watchgate_detail = watchgate
    revenue_line, revenue_detail = revenue
    queue_line, queue_detail, queue_ok = queue
    catalog_line, catalog_detail = catalog

    headline = _headline(queue_ok)

    # Primary (one-screen) block: the scannable verdict + one line per surface.
    primary: list[str] = [
        headline,
        "",
        f"👥 {funnel}",
        f"🎟 {watchgate_line}",
        f"📣 {attribution}",
        f"💰 {revenue_line}",
        f"📥 {queue_line}",
        f"🎬 {catalog_line}",
        f"🕒 {complaints}",
    ]

    # Collapsed technical view: the heavy/raw rows (per-source split, ledger split, newest failed error).
    detail: list[str] = [f">>> {t('getme.metrics.detail_title')}"]
    for line in (watchgate_detail, revenue_detail, queue_detail, catalog_detail):
        if line:
            detail.append(f">>> {line}")

    blocks: list[str] = ["\n".join(primary)]
    if len(detail) > 1:  # only render the blockquote when it carries at least one real row
        blocks.append("\n".join(detail))
    return "\n\n".join(blocks)


SECTION = register(Section(id="metrics", icon="📊", title_key="getme.sec.metrics.title", order=40, render=render))
