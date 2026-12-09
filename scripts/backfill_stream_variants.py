#!/usr/bin/env python3
"""One-time backfill of public_titles.stream_variants (ADR-013 Faza 1b quality selector).

Existing PublicTitle rows were ingested before multi-quality storage — they carry a single `stream_url`.
This reads the crawled catalog.json, computes all http(s) qualities per film (via the ingest transform), and
UPDATEs ONLY `public_titles.stream_variants` in the PLATFORM store — genres/other columns and the core store
are untouched (genres live in core.db). Idempotent; safe to re-run.

Usage:
  python3 scripts/backfill_stream_variants.py --dry-run
  python3 scripts/backfill_stream_variants.py [--db platform/backend/data/tezkino.db]
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Optional

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if f"{str(_ROOT)}/core/src" not in sys.path:
    sys.path.insert(0, f"{str(_ROOT)}/core/src")

from scripts.ingest_asilmedia import ContentDraft, load_catalog, transform_record  # noqa: E402

DEFAULT_DB = _ROOT / "platform" / "backend" / "data" / "tezkino.db"


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--db", default=str(DEFAULT_DB), help="Platform SQLite DB (public_titles)."
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    records = load_catalog(_ROOT / "data" / "asilmedia" / "catalog.json")
    pairs: list[tuple[str, str]] = []  # (tezkino_id, variants_json)
    for rec in records:
        try:
            draft = transform_record(rec)
        except Exception:  # noqa: BLE001
            continue
        if isinstance(draft, ContentDraft) and draft.stream_variants:
            pairs.append(
                (
                    draft.custom_code,
                    json.dumps(draft.stream_variants, ensure_ascii=False),
                )
            )

    db = Path(args.db)
    if not db.is_file():
        print(f"Platform DB not found: {db}", file=sys.stderr)
        return 1

    con = sqlite3.connect(str(db))
    try:
        cur = con.cursor()
        if args.dry_run:
            ids = [tid for tid, _ in pairs]
            ph = ",".join("?" * len(ids)) if ids else "NULL"
            present = cur.execute(
                f"SELECT COUNT(*) FROM public_titles WHERE tezkino_id IN ({ph})", ids
            ).fetchone()[0]
            multi = sum(1 for _, v in pairs if len(json.loads(v)) > 1)
            print(
                f"DRY RUN: {len(pairs)} films with variants ({multi} multi-quality), {present} match a row."
            )
        else:
            cur.executemany(
                "UPDATE public_titles SET stream_variants = ? WHERE tezkino_id = ?",
                [(v, tid) for tid, v in pairs],
            )
            con.commit()
            filled = cur.execute(
                "SELECT COUNT(*) FROM public_titles WHERE stream_variants IS NOT NULL"
            ).fetchone()[0]
            print(
                f"Backfilled stream_variants on {filled} public_titles rows (of {len(pairs)} computed)."
            )
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
