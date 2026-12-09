#!/usr/bin/env python3
"""Genre enrichment for the AsilMedia catalog — one-time derivation of a REAL genre per film.

The crawl has no genre metadata (only site `categories` + free-text `synopsis`), so the cinema's
genre navigation (sidebar + home grid, 17 fixed Uzbek labels) filtered to empty. This tool derives a
single primary genre per film from its title + synopsis (classification done externally, e.g. by an LLM
batch) and writes it into `MediaContent.genre`.

Two modes (the classification itself happens between them):

  extract  — read catalog.json (READ-ONLY), keep only records that ingest as films (reuses
             ingest_asilmedia.transform_record), and emit batch files of {numeric_id, title, synopsis,
             year} for the classifier to Read.

  apply    — read a {numeric_id: genre} JSON map, validate each genre against the fixed taxonomy, and
             bulk-UPDATE core `mediacontent.genre` by numeric_id. Idempotent; reports the new distribution.

The genre filter is ILIKE '%label%' (substring) so one stored primary label per film is enough.

Usage:
  python3 scripts/enrich_genres.py extract --batch-size 150 --out-dir <dir>
  python3 scripts/enrich_genres.py apply --map <genres.json> [--core-db platform/backend/data/core.db]
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any, Optional

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if f"{str(_ROOT)}/core/src" not in sys.path:
    sys.path.insert(0, f"{str(_ROOT)}/core/src")

from scripts.ingest_asilmedia import ContentDraft, load_catalog, transform_record  # noqa: E402

# The 17 genre labels shown in the cinema (platform/cinema/src/lib/taxonomy.ts GENRES). The classifier MUST
# pick exactly one of these per film; `apply` rejects anything outside the set. Kept here verbatim (straight
# apostrophe in Qo'rqinchli) so the stored value is a literal substring of the browse `genre` param.
TAXONOMY: tuple[str, ...] = (
    "Jangari",
    "Komediya",
    "Triller",
    "Drama",
    "Oilaviy",
    "Multfilm",
    "Fantastika",
    "Ilmiy-fantastika",
    "Qo'rqinchli",
    "Melodrama",
    "Detektiv",
    "Tarixiy",
    "Sarguzasht",
    "Hujjatli",
    "Sport",
    "Musiqiy",
    "Fentezi",
)

DEFAULT_CORE_DB = _ROOT / "platform" / "backend" / "data" / "core.db"
DEFAULT_MAP = (
    _ROOT / "data" / "asilmedia" / "genres.json"
)  # committed derived map (reproducible apply)
_SYNOPSIS_MAX = (
    700  # cap per-film synopsis in batch files to keep classifier token cost bounded
)


def _film_records() -> list[dict[str, Any]]:
    """Every catalog record that ingests as a film → {numeric_id, title, synopsis, year}. Order-stable."""
    records = load_catalog(_ROOT / "data" / "asilmedia" / "catalog.json")
    out: list[dict[str, Any]] = []
    for rec in records:
        try:
            draft = transform_record(rec)
        except Exception:  # noqa: BLE001 — malformed id etc.: not in the DB, skip
            continue
        if not isinstance(draft, ContentDraft):
            continue  # Skip (non-film / no-stream) — not ingested, nothing to enrich
        synopsis = rec.get("synopsis")
        out.append(
            {
                "numeric_id": draft.numeric_id,
                "title": (rec.get("title") or "")[:200],
                "synopsis": (synopsis or "").strip()[:_SYNOPSIS_MAX]
                if isinstance(synopsis, str)
                else "",
                "year": draft.release_year,
            }
        )
    return out


def cmd_extract(args: argparse.Namespace) -> int:
    films = _film_records()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    size = args.batch_size
    batches = [films[i : i + size] for i in range(0, len(films), size)]
    for i, batch in enumerate(batches):
        (out_dir / f"batch_{i:03d}.json").write_text(
            json.dumps(batch, ensure_ascii=False, indent=0), encoding="utf-8"
        )
    manifest = {
        "total_films": len(films),
        "batch_size": size,
        "batch_count": len(batches),
        "out_dir": str(out_dir),
        "taxonomy": list(TAXONOMY),
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    raw = json.loads(Path(args.map).read_text(encoding="utf-8"))
    # Accept either {numeric_id: genre} or [{numeric_id, genre}, ...]
    pairs: list[tuple[int, str]] = []
    items = (
        raw.items()
        if isinstance(raw, dict)
        else ((r["numeric_id"], r["genre"]) for r in raw)
    )
    valid = set(TAXONOMY)
    invalid: list[tuple[Any, Any]] = []
    for nid, genre in items:
        try:
            nid_i = int(nid)
        except (TypeError, ValueError):
            invalid.append((nid, genre))
            continue
        if genre not in valid:
            invalid.append((nid, genre))
            continue
        pairs.append((nid_i, genre))

    if invalid:
        print(
            f"WARNING: {len(invalid)} entries rejected (bad id or genre off-taxonomy). Sample:"
        )
        for nid, g in invalid[:10]:
            print(f"    id={nid!r} genre={g!r}")

    core_db = Path(args.core_db)
    if not core_db.is_file():
        print(f"Core DB not found: {core_db}", file=sys.stderr)
        return 1

    con = sqlite3.connect(str(core_db))
    try:
        cur = con.cursor()
        if args.dry_run:
            ids = [nid for nid, _ in pairs]
            placeholders = ",".join("?" * len(ids)) if ids else "NULL"
            present = cur.execute(
                f"SELECT COUNT(*) FROM mediacontent WHERE numeric_id IN ({placeholders})",
                ids,
            ).fetchone()[0]
            print(
                f"DRY RUN: {len(pairs)} valid classifications, {present} match a row in mediacontent."
            )
        else:
            cur.executemany(
                "UPDATE mediacontent SET genre = ? WHERE numeric_id = ?",
                [(g, nid) for nid, g in pairs],
            )
            con.commit()
            print(
                f"Updated genre on {cur.rowcount if cur.rowcount != -1 else len(pairs)} rows (of {len(pairs)})."
            )
        print("\nNew genre distribution:")
        for g, n in cur.execute(
            "SELECT genre, COUNT(*) FROM mediacontent GROUP BY genre ORDER BY COUNT(*) DESC"
        ).fetchall():
            print(f"  {g!r}: {n}")
    finally:
        con.close()
    return 0


def cmd_retitle(args: argparse.Namespace) -> int:
    """Recompute clean titles from catalog.json (via the improved clean_title in transform_record)
    and UPDATE ONLY mediacontent.title — genres and every other column are left untouched. Idempotent."""
    records = load_catalog(_ROOT / "data" / "asilmedia" / "catalog.json")
    pairs: list[tuple[int, str]] = []
    for rec in records:
        try:
            draft = transform_record(rec)
        except Exception:  # noqa: BLE001 — malformed id: not in the DB, skip
            continue
        if isinstance(draft, ContentDraft):
            pairs.append((draft.numeric_id, draft.title))

    core_db = Path(args.core_db)
    if not core_db.is_file():
        print(f"Core DB not found: {core_db}", file=sys.stderr)
        return 1

    con = sqlite3.connect(str(core_db))
    try:
        cur = con.cursor()
        current = {
            nid: t
            for nid, t in cur.execute("SELECT numeric_id, title FROM mediacontent")
        }
        changed = [(nid, t) for nid, t in pairs if nid in current and current[nid] != t]
        if args.dry_run:
            print(
                f"DRY RUN: {len(pairs)} films, {len(changed)} titles would change. Sample:"
            )
            for nid, t in changed[:15]:
                print(f"    {nid}: {current[nid]!r} -> {t!r}")
        else:
            cur.executemany(
                "UPDATE mediacontent SET title = ? WHERE numeric_id = ?",
                [(t, nid) for nid, t in pairs],
            )
            con.commit()
            print(
                f"Retitled: {len(changed)} of {len(pairs)} titles changed (genres untouched)."
            )
    finally:
        con.close()
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ex = sub.add_parser(
        "extract", help="Emit classifier batch files from catalog.json."
    )
    p_ex.add_argument("--batch-size", type=int, default=150)
    p_ex.add_argument("--out-dir", required=True)
    p_ex.set_defaults(func=cmd_extract)

    p_ap = sub.add_parser("apply", help="Write a {numeric_id: genre} map into core.db.")
    p_ap.add_argument(
        "--map",
        default=str(DEFAULT_MAP),
        help="Genre map JSON (default: committed data/asilmedia/genres.json).",
    )
    p_ap.add_argument("--core-db", default=str(DEFAULT_CORE_DB))
    p_ap.add_argument("--dry-run", action="store_true")
    p_ap.set_defaults(func=cmd_apply)

    p_rt = sub.add_parser(
        "retitle", help="Recompute clean titles into core.db (genres untouched)."
    )
    p_rt.add_argument("--core-db", default=str(DEFAULT_CORE_DB))
    p_rt.add_argument("--dry-run", action="store_true")
    p_rt.set_defaults(func=cmd_retitle)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
