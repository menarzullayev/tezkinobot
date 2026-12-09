#!/usr/bin/env python3
"""Mint reel-funnel codes for every existing film (ADR-024, decision #9: regenerate all).

Every published film needs an AUTO code on each of the six platforms. The mint is idempotent per
(film, platform), so this is safe to re-run and safe to interrupt — a second pass fills only the slots the
first pass missed. It writes ONLY the new `content_codes` table; `numeric_id` / `custom_code` on
`mediacontent` are left untouched.

The codes come out variable-length (min 3), shortest-first: with ~9,277 films × 6 platforms the whole batch
sits at ≤5 digits (ADR-024 math).

Usage (from repo root, with core DB_URL set as the platform backend uses):
  DB_URL="sqlite+aiosqlite:///platform/backend/data/core.db" python3 scripts/backfill_content_codes.py --dry-run
  DB_URL="sqlite+aiosqlite:///platform/backend/data/core.db" python3 scripts/backfill_content_codes.py
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Repo root on the path so `core` imports work when run as a script.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, f"{os.path.dirname(os.path.dirname(os.path.abspath(__file__)))}/core/src")

from core.db.models import CodePlatform, ContentCode, MediaContent  # noqa: E402
from core.services import code_mint  # noqa: E402


async def _verify_coverage(db_url: str) -> tuple[bool, int]:
    """Return (all_films_have_all_platform_slots, missing_slot_count)."""
    engine = create_async_engine(db_url)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    target_per_film = len(CodePlatform)

    async with Session() as db:
        film_ids = [
            row
            for row in (
                await db.execute(select(MediaContent.id).order_by(MediaContent.id))
            ).scalars()
        ]
        missing = 0
        for fid in film_ids:
            have = int(
                (
                    await db.execute(
                        select(func.count(ContentCode.id)).where(
                            ContentCode.content_id == fid,
                            ContentCode.is_custom.is_(False),
                        )
                    )
                ).scalar_one()
            )
            if have < target_per_film:
                missing += target_per_film - have
    await engine.dispose()
    return missing == 0, missing


async def _run(db_url: str, dry_run: bool, batch: int) -> int:
    engine = create_async_engine(db_url)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with Session() as db:
        film_ids = [
            row
            for row in (
                await db.execute(select(MediaContent.id).order_by(MediaContent.id))
            ).scalars()
        ]
        before = int(
            (await db.execute(select(func.count(ContentCode.id)))).scalar_one()
        )

    print(
        f"films: {len(film_ids)} · existing codes: {before} · target: {len(film_ids) * len(CodePlatform)}"
    )
    if dry_run:
        print("(dry-run — nothing written)")
        await engine.dispose()
        return 0

    minted = 0
    # Commit per batch of films so an interruption leaves a consistent, resumable prefix.
    for start in range(0, len(film_ids), batch):
        chunk = film_ids[start : start + batch]
        async with Session() as db:
            for fid in chunk:
                codes = await code_mint.mint_all_platforms(db, fid)
                minted += len(codes)
            await db.commit()
        print(f"  …{min(start + batch, len(film_ids))}/{len(film_ids)} films")

    async with Session() as db:
        total = int((await db.execute(select(func.count(ContentCode.id)))).scalar_one())
        lengths = Counter(
            len(c)
            for c in (
                await db.execute(
                    select(ContentCode.code).where(ContentCode.is_custom.is_(False))
                )
            ).scalars()
        )
    await engine.dispose()

    print(
        f"done · codes now: {total} (was {before}) · length spread: {dict(sorted(lengths.items()))}"
    )
    return total


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db", default=os.environ.get("DB_URL"), help="core DB URL (or set DB_URL)"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="report the plan, write nothing"
    )
    parser.add_argument(
        "--batch", type=int, default=500, help="films per commit (resume granularity)"
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="exit 0 only when every film has all platform codes (no mint)",
    )
    args = parser.parse_args()
    if not args.db:
        parser.error("no DB URL — pass --db or set DB_URL")
    if args.verify:
        ok, missing = asyncio.run(_verify_coverage(args.db))
        print(f"verify: {'OK' if ok else 'INCOMPLETE'} · missing slots: {missing}")
        raise SystemExit(0 if ok else 1)
    asyncio.run(_run(args.db, args.dry_run, args.batch))


if __name__ == "__main__":
    main()
