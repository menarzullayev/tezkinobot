#!/usr/bin/env python3
"""Seed ZO'R TV live HLS into both Tezkino stores (catalog + ticket bridge).

Writes:
  * core ``MediaContent`` — numeric_id=91016, custom_code=live-zortv
  * platform ``PublicTitle`` — source_type=proxy, Cinerama #1016 HLS variants

Idempotent upsert. Pure draft builder is unit-testable without a database.

Usage:
  python3 scripts/seed_zortv_live.py --dry-run
  python3 scripts/seed_zortv_live.py
  python3 scripts/seed_zortv_live.py --db-url ... --core-db-url ...
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

_ROOT = Path(__file__).resolve().parents[1]
_BACKEND = _ROOT / "platform" / "backend"
for _p in (str(_ROOT), str(_BACKEND)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
    if f"{_p}/core/src" not in sys.path:
        sys.path.insert(0, f"{_p}/core/src")

TEZKINO_ID = "live-zortv"
NUMERIC_ID = 91016
BASE = "https://stream8.cinerama.uz/1016"

STREAM_VARIANTS = {
    "1080p": f"{BASE}/tracks-v1a1/mono.m3u8",
    "720p": f"{BASE}/tracks-v2a1/mono.m3u8",
    "576p": f"{BASE}/tracks-v3a1/mono.m3u8",
}
DEFAULT_STREAM = STREAM_VARIANTS["1080p"]


@dataclass(frozen=True)
class ZorTvDraft:
    """Canonical Zo'r TV seed payload (both stores)."""

    content_type: str
    numeric_id: int
    custom_code: str
    title: str
    description: str
    genre: str
    country: str
    language: str
    is_published: bool
    stream_url: str
    stream_variants: dict[str, str]
    access_policy: str
    source_type: str


def build_draft() -> ZorTvDraft:
    """Pure factory — no DB. Used by the seed writer and unit tests."""
    return ZorTvDraft(
        content_type="movie",
        numeric_id=NUMERIC_ID,
        custom_code=TEZKINO_ID,
        title="ZO'R TV",
        description="ZO'R TV jonli efir — Full HD (Cinerama HLS).",
        genre="Jonli TV",
        country="O'zbekiston",
        language="uz",
        is_published=True,
        stream_url=DEFAULT_STREAM,
        stream_variants=dict(STREAM_VARIANTS),
        access_policy="free_public",
        source_type="proxy",
    )


def draft_as_dict(draft: ZorTvDraft) -> dict[str, Any]:
    """JSON-serializable shape for dry-run / tests."""
    return {
        "content_type": draft.content_type,
        "numeric_id": draft.numeric_id,
        "custom_code": draft.custom_code,
        "title": draft.title,
        "description": draft.description,
        "genre": draft.genre,
        "country": draft.country,
        "language": draft.language,
        "is_published": draft.is_published,
        "stream_url": draft.stream_url,
        "stream_variants": draft.stream_variants,
        "access_policy": draft.access_policy,
        "source_type": draft.source_type,
    }


async def write_zortv(
    core_session: Any, platform_session: Any, draft: ZorTvDraft
) -> str:
    """Upsert core MediaContent + platform PublicTitle. Returns 'created' or 'updated'."""
    from sqlalchemy import select

    from app.infrastructure.models import PublicTitle
    from core.db.models.enums import MediaContentType
    from core.db.queries.admin_queries import create_content, update_content
    from core.db.queries.media_queries import get_media_content_by_numeric_id
    from core.schemas.content import MediaContentCreate

    create = MediaContentCreate(
        content_type=draft.content_type,
        numeric_id=draft.numeric_id,
        title=draft.title,
        custom_code=draft.custom_code,
        description=draft.description,
        genre=draft.genre,
        country=draft.country,
        language=draft.language,
        is_published=draft.is_published,
    )
    fields = create.model_dump()
    ct_enum = MediaContentType(draft.content_type)

    existing = await get_media_content_by_numeric_id(
        core_session, draft.numeric_id, include_unpublished=True
    )
    if existing is None:
        await create_content(core_session, ct_enum, fields)
        action = "created"
    else:
        await update_content(core_session, existing.id, fields)
        action = "updated"
    await core_session.commit()

    result = await platform_session.execute(
        select(PublicTitle).where(PublicTitle.tezkino_id == draft.custom_code)
    )
    row = result.scalar_one_or_none()
    if row is None:
        row = PublicTitle(tezkino_id=draft.custom_code)
        platform_session.add(row)
    row.source_type = draft.source_type
    row.stream_url = draft.stream_url
    row.stream_variants = json.dumps(draft.stream_variants, ensure_ascii=False)
    row.access_policy = draft.access_policy
    row.is_active = True
    row.title = draft.title
    await platform_session.commit()
    return action


def _make_async_engine(db_url: str):
    from sqlalchemy.engine import make_url
    from sqlalchemy.ext.asyncio import create_async_engine

    url = make_url(db_url)
    if url.drivername == "postgresql":
        url = url.set(drivername="postgresql+asyncpg")
        if "schema" in url.query:
            query = dict(url.query)
            del query["schema"]
            url = url.set(query=query)
    elif url.drivername == "sqlite":
        url = url.set(drivername="sqlite+aiosqlite")
    return create_async_engine(url, pool_pre_ping=True)


async def _run_with_dbs(core_url: str, platform_url: str, draft: ZorTvDraft) -> str:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    core_engine = _make_async_engine(core_url)
    platform_engine = _make_async_engine(platform_url)
    core_sm = async_sessionmaker(
        core_engine, class_=AsyncSession, expire_on_commit=False
    )
    platform_sm = async_sessionmaker(
        platform_engine, class_=AsyncSession, expire_on_commit=False
    )
    try:
        async with core_sm() as core_session, platform_sm() as platform_session:
            return await write_zortv(core_session, platform_session, draft)
    finally:
        await core_engine.dispose()
        await platform_engine.dispose()


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Print draft only; no DB writes."
    )
    parser.add_argument(
        "--db-url", default=None, help="Platform DB URL (default: settings)."
    )
    parser.add_argument(
        "--core-db-url", default=None, help="Core DB URL (default: settings)."
    )
    args = parser.parse_args(argv)

    draft = build_draft()
    payload = draft_as_dict(draft)

    if args.dry_run:
        print("ZO'R TV seed (DRY RUN — no DB writes)")
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    from app.config import get_settings

    settings = get_settings()
    core_url = args.core_db_url or settings.core_database_url
    platform_url = args.db_url or settings.database_url
    action = asyncio.run(_run_with_dbs(core_url, platform_url, draft))
    print(
        f"ZO'R TV seed: {action} — {draft.custom_code} / numeric_id={draft.numeric_id}"
    )
    print(f"  stream_url: {draft.stream_url}")
    print(f"  variants  : {', '.join(draft.stream_variants)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
