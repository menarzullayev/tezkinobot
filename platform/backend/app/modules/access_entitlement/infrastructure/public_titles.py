"""
Public cinema title index: tezkino_id → storage channel message / file refs.

Seeded from JSON (stream-proxy data/index.json compatible) so code can land
without a live Telegram session. Play still requires MTProto at request time.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models import PublicTitle
from app.infrastructure.telegram_variants import dump_telegram_variants, normalize_telegram_variants

logger = logging.getLogger(__name__)


def _seed_candidates(here: Path | None = None) -> list[Path]:
    """Candidate seed locations, computed lazily and depth-guarded.

    This file is app/modules/access_entitlement/infrastructure/public_titles.py, so from it: parents[3] is the
    `app` package, parents[4] is the backend folder (/app in the container image: the Dockerfile ships /app/data)
    and parents[5] is the platform folder (repo layout only). A shallower location yields no candidates instead of
    an IndexError, so a missing seed is reported as "no seed" and never crashes startup.
    """
    location = Path(__file__).resolve() if here is None else here
    parents = location.parents
    if len(parents) <= 4:
        return []
    candidates = [parents[4] / "data" / "public_titles.json"]  # backend/data (== /app/data in the image)
    if len(parents) > 5:
        candidates.append(parents[5] / "data" / "public_titles.json")  # platform/data (repo layout)
    return candidates


def find_seed_path() -> Path | None:
    for path in _seed_candidates():
        if path.is_file():
            return path
    return None


def load_seed_entries(path: Path | None = None) -> dict[str, dict[str, Any]]:
    seed = path or find_seed_path()
    if not seed:
        return {}
    try:
        raw = json.loads(seed.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        logger.warning("Failed to read public titles seed %s: %s", seed, e)
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): v for k, v in raw.items() if isinstance(v, dict)}


def entry_to_fields(tezkino_id: str, entry: dict[str, Any]) -> dict[str, Any]:
    fields = {
        "tezkino_id": tezkino_id,
        "chat_id": entry.get("chatId") or entry.get("chat_id"),
        "channel_message_id": entry.get("messageId") or entry.get("channel_message_id"),
        "file_id": entry.get("fileId") or entry.get("file_id"),
        "file_unique_id": entry.get("fileUniqueId") or entry.get("file_unique_id"),
        "file_size": entry.get("size") or entry.get("file_size"),
        "mime_type": entry.get("mime") or entry.get("mime_type") or "video/mp4",
        "title": entry.get("title") or tezkino_id,
        "duration": entry.get("duration"),
        # Per-title watch-access policy (ADR-011). None here → whitelist skips it below, so the DB column
        # default ('free_public') applies on insert and an existing row is NOT clobbered on update.
        "access_policy": entry.get("access_policy") or entry.get("accessPolicy"),
    }
    if entry.get("source_type"):
        fields["source_type"] = str(entry["source_type"])
    if entry.get("clear_proxy"):
        fields["clear_proxy"] = True
    tv = entry.get("telegram_variants") or entry.get("telegramVariants")
    if tv is not None:
        if isinstance(tv, str):
            fields["telegram_variants"] = tv
        elif isinstance(tv, dict):
            normalized = normalize_telegram_variants(tv)
            if normalized:
                fields["telegram_variants"] = dump_telegram_variants(normalized)
    return fields


async def upsert_public_title(db: AsyncSession, fields: dict[str, Any]) -> PublicTitle:
    tezkino_id = fields["tezkino_id"]
    result = await db.execute(select(PublicTitle).where(PublicTitle.tezkino_id == tezkino_id))
    row = result.scalar_one_or_none()
    if row is None:
        row = PublicTitle(tezkino_id=tezkino_id)
        db.add(row)

    for key in (
        "chat_id",
        "channel_message_id",
        "file_id",
        "file_unique_id",
        "file_size",
        "mime_type",
        "title",
        "duration",
        "access_policy",
        "source_type",
        "telegram_variants",
    ):
        if key in fields and fields[key] is not None:
            setattr(row, key, fields[key])

    if fields.get("clear_proxy"):
        row.stream_url = None
        row.stream_variants = None

    await db.commit()
    await db.refresh(row)
    return row


async def seed_public_titles(db: AsyncSession) -> int:
    """Insert/update public titles from seed JSON. Returns number of entries."""
    entries = load_seed_entries()
    if not entries:
        logger.info("No public titles seed file found; skipping seed")
        return 0
    count = 0
    for tezkino_id, entry in entries.items():
        fields = entry_to_fields(tezkino_id, entry)
        if fields.get("channel_message_id") is None and not fields.get("file_id"):
            logger.warning("Skipping seed %s: no messageId/fileId", tezkino_id)
            continue
        await upsert_public_title(db, fields)
        count += 1
    logger.info("Seeded %d public title(s) from JSON", count)
    return count


async def get_public_title(db: AsyncSession, tezkino_id: str) -> PublicTitle | None:
    """Serving-path lookup (used by /v1/ticket create_ticket AND /v1/play play_title). Filters
    `is_active` so a SUSPENDED title (copyright `hide` takedown, ADR-013 Faza 2) returns None → BOTH endpoints
    404, i.e. serving is stopped, not just BROWSE. Admin/takedown code must use `get_public_title_for_admin`
    instead (it needs to find a suspended row to delete/reactivate it)."""
    result = await db.execute(
        select(PublicTitle).where(
            PublicTitle.tezkino_id == tezkino_id,
            PublicTitle.is_active.is_(True),
        )
    )
    return result.scalar_one_or_none()


async def get_public_title_for_admin(db: AsyncSession, tezkino_id: str) -> PublicTitle | None:
    """Admin/takedown lookup — like `get_public_title` but WITHOUT the `is_active` serving filter, so an already
    SUSPENDED row is still found. Used by the complaint action path: `hide` suspends the row, and `delete` must
    still remove a row that a prior `hide` already suspended (otherwise an orphan streaming row would leak)."""
    result = await db.execute(select(PublicTitle).where(PublicTitle.tezkino_id == tezkino_id))
    return result.scalar_one_or_none()


async def get_watchable_public_title(db: AsyncSession, tezkino_id: str) -> PublicTitle | None:
    """ADR-012 A1 bridge lookup: return the PublicTitle for `tezkino_id` ONLY when it has a valid streamable
    source — i.e. it is actually playable via `/v1/ticket`+`/v1/play`.

    ADR-013 hybrid serving makes "streamable source" source-type aware:
      - `source_type='telegram'` → streamable iff `channel_message_id IS NOT NULL` (storage-channel message,
        the proven MTProto Range path);
      - `source_type='proxy'`    → streamable iff `stream_url IS NOT NULL` (a crawled public source the play
        endpoint 302-redirects to after the gate) AND the URL is not on the known-dead proxy host denylist.
    `youtube_embed` is reserved (Phase 3) and matches neither branch, so it is not watchable yet.

    A catalog film is "watchable" when such a row exists whose `tezkino_id == content.custom_code`. A row whose
    source column is NULL (metadata-only telegram seed, or a proxy row missing its URL) is NOT streamable, so it
    does not make the film watchable.
    """
    from app.infrastructure.dead_proxy_hosts import proxy_urls_all_dead

    result = await db.execute(
        select(PublicTitle).where(
            PublicTitle.tezkino_id == tezkino_id,
            # A suspended title (copyright `hide` takedown, ADR-013 Faza 2) is not streamable → the catalog detail
            # shows is_watchable=False, consistent with /v1/ticket + /v1/play 404ing on it.
            PublicTitle.is_active.is_(True),
            or_(
                and_(
                    PublicTitle.source_type == "telegram",
                    PublicTitle.channel_message_id.is_not(None),
                ),
                and_(
                    PublicTitle.source_type == "proxy",
                    PublicTitle.stream_url.is_not(None),
                ),
            ),
        )
    )
    row = result.scalar_one_or_none()
    if row is None:
        return None
    if getattr(row, "source_type", None) == "proxy" and proxy_urls_all_dead(
        getattr(row, "stream_url", None), getattr(row, "stream_variants", None)
    ):
        return None
    return row


async def list_public_title_ids(db: AsyncSession) -> list[str]:
    result = await db.execute(select(PublicTitle.tezkino_id).order_by(PublicTitle.tezkino_id))
    return [row[0] for row in result.all()]


async def delete_public_title(db: AsyncSession, public_title: PublicTitle) -> None:
    """Mark one serving row for deletion (full takedown). No commit."""
    await db.delete(public_title)
