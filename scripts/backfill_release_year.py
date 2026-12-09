#!/usr/bin/env python3
"""One-time backfill of core `mediacontent.release_year` after the crawler's year fix.

The old crawler took the first 4-digit number in `"<title> <url>"` as the release year, so a
number in the film's name or the asilmedia post id in the URL became the year. `crawl_asilmedia`
now derives it correctly, but rows already written keep the bad value until a re-crawl.

The DB stores a cleaned title with the SEO tail stripped, so the year is no longer recoverable
from it. This script reads the crawl output (which still holds the full SEO title), re-derives the
year with the crawler's own `_year_from_title`, and updates matched rows.

Deliberately conservative — it only writes when BOTH hold:
  * the stored year is impossible (> next year), or absent, or disagrees with an anchored match
  * the re-derived year came from a language-marker anchor ("... 2020 Uzbek tilida ...")

A bare trailing number is good enough for a fresh crawl but not for overwriting a stored value,
so the `last plausible year` fallback is NOT used here.

Usage:
  python3 scripts/backfill_release_year.py                 # dry run, prints the plan
  python3 scripts/backfill_release_year.py --apply         # writes
  python3 scripts/backfill_release_year.py --db path.db --catalog path.json
"""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if f"{str(ROOT)}/core/src" not in sys.path:
    sys.path.insert(0, f"{str(ROOT)}/core/src")

from core.constants.bridge_id import parse_bridge_numeric_id  # noqa: E402

DEFAULT_DB = ROOT / "platform" / "backend" / "data" / "core.db"
DEFAULT_CATALOG = ROOT / "data" / "asilmedia" / "catalog.json"


def _load_crawler():
    """Import the crawler for its year helpers without running its CLI."""
    spec = importlib.util.spec_from_file_location(
        "_crawl_asilmedia", ROOT / "scripts" / "crawl_asilmedia.py"
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load scripts/crawl_asilmedia.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def anchored_year(crawler, title: str) -> int | None:
    """Year only when a language marker vouches for it — no bare-number guessing."""
    for pattern in crawler._YEAR_ANCHORS:
        m = pattern.search(title)
        if m:
            return crawler._plausible_year(int(m.group(1)))
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    ap.add_argument("--apply", action="store_true", help="write; otherwise dry run")
    ap.add_argument(
        "--null-impossible",
        action="store_true",
        help="after the anchored pass, NULL any year still above the clamp — those came from the "
        "URL post id or from a number in the film's name, and no real year is recoverable.",
    )
    args = ap.parse_args()

    if not args.db.is_file():
        print(f"DB not found: {args.db}", file=sys.stderr)
        return 2
    if not args.catalog.is_file():
        print(f"catalog not found: {args.catalog}", file=sys.stderr)
        return 2

    crawler = _load_crawler()
    max_year = crawler._plausible_year(9999) or 0  # None; use the clamp directly below
    from datetime import datetime, timezone

    max_year = datetime.now(timezone.utc).year + 1

    raw = json.loads(args.catalog.read_text(encoding="utf-8"))
    rows = raw if isinstance(raw, list) else list(raw.values())
    # asilmedia id -> full SEO title
    seo: dict[str, str] = {
        str(r.get("id")): (r.get("title") or "") for r in rows if r.get("id")
    }

    con = sqlite3.connect(args.db)
    con.row_factory = sqlite3.Row
    db_rows = con.execute(
        "SELECT id, custom_code, release_year, title FROM mediacontent"
    ).fetchall()

    planned: list[tuple[int, int | None, int, str]] = []
    unmatched = 0
    for row in db_rows:
        code = (row["custom_code"] or "").strip()
        # ingest writes custom_code as "as-<asilmedia id>"
        num = parse_bridge_numeric_id(code)
        asil_id = str(num) if num is not None else None
        title = seo.get(asil_id or "")
        if not title:
            if row["release_year"] is not None and row["release_year"] > max_year:
                unmatched += 1
            continue
        new = anchored_year(crawler, title)
        if new is None:
            continue
        old = row["release_year"]
        impossible = old is not None and old > max_year
        if old is None or impossible or old != new:
            planned.append((row["id"], old, new, row["title"][:48]))

    print(f"DB rows            : {len(db_rows):,}")
    print(f"catalog rows       : {len(rows):,}")
    print(f"planned updates    : {len(planned):,}")
    print(f"impossible, no SEO : {unmatched}  (cannot be recovered without a re-crawl)")
    print()
    for _id, old, new, title in planned[:25]:
        print(f"  {str(old):>5} -> {new}   {title}")
    if len(planned) > 25:
        print(f"  … and {len(planned) - 25:,} more")

    if not args.apply:
        print("\nDRY RUN — nothing written. Re-run with --apply.")
        return 0

    with con:
        con.executemany(
            "UPDATE mediacontent SET release_year = ? WHERE id = ?",
            [(new, _id) for _id, _old, new, _t in planned],
        )
    print(f"\nApplied {len(planned):,} updates to {args.db}")
    left = con.execute(
        "SELECT COUNT(*) FROM mediacontent WHERE release_year > ?", (max_year,)
    ).fetchone()[0]
    print(f"rows still above {max_year}: {left}")

    if left and args.null_impossible:
        with con:
            con.execute(
                "UPDATE mediacontent SET release_year = NULL WHERE release_year > ?",
                (max_year,),
            )
        print(f"nulled {left} unrecoverable year(s) — better absent than invented")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
