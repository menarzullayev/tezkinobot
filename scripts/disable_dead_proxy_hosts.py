#!/usr/bin/env python3
"""One-shot: clear stream_url / stream_variants for proxy titles on known-dead CDN hosts.

Makes those titles browse-only (`is_watchable=false` via null stream_url). Does NOT set
`is_active=False` (copyright takedown path) so a later ingest with a live URL can restore
playback without admin reactivation.

Usage:
  python3 scripts/disable_dead_proxy_hosts.py --dry-run
  python3 scripts/disable_dead_proxy_hosts.py
  python3 scripts/disable_dead_proxy_hosts.py --db platform/backend/data/tezkino.db
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from urllib.parse import urlparse

_ROOT = Path(__file__).resolve().parents[1]
_BACKEND = _ROOT / "platform" / "backend"
for _p in (str(_ROOT), str(_BACKEND)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
    if f"{_p}/core/src" not in sys.path:
        sys.path.insert(0, f"{_p}/core/src")

from app.infrastructure.dead_proxy_hosts import DEAD_PROXY_HOSTS  # noqa: E402

DEFAULT_DB = _ROOT / "platform" / "backend" / "data" / "tezkino.db"


def _host(url: str | None) -> str | None:
    if not url:
        return None
    try:
        h = urlparse(url.strip()).hostname
    except ValueError:
        return None
    return h.lower() if h else None


def _row_hits_dead(stream_url: str | None, stream_variants: str | None) -> bool:
    if _host(stream_url) in DEAD_PROXY_HOSTS:
        return True
    if not stream_variants:
        return False
    try:
        parsed = json.loads(stream_variants)
    except (ValueError, TypeError):
        return False
    if not isinstance(parsed, dict):
        return False
    return any(
        _host(u) in DEAD_PROXY_HOSTS for u in parsed.values() if isinstance(u, str)
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--db", default=str(DEFAULT_DB), help="Platform SQLite DB (public_titles)."
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Report only; no DB writes"
    )
    args = parser.parse_args(argv)

    db = Path(args.db)
    if not db.is_file():
        print(f"Platform DB not found: {db}", file=sys.stderr)
        return 1

    conn = sqlite3.connect(db)
    try:
        rows = conn.execute(
            "SELECT tezkino_id, stream_url, stream_variants FROM public_titles WHERE source_type='proxy'"
        ).fetchall()
        touched: list[str] = []
        for tid, stream_url, variants in rows:
            if not _row_hits_dead(stream_url, variants):
                continue
            touched.append(tid)
            if not args.dry_run:
                conn.execute(
                    "UPDATE public_titles SET stream_url=NULL, stream_variants=NULL WHERE tezkino_id=?",
                    (tid,),
                )
        if not args.dry_run:
            conn.commit()
    finally:
        conn.close()

    mode = "DRY-RUN" if args.dry_run else "APPLIED"
    print(f"[{mode}] dead-proxy stream clear: {len(touched)} title(s)")
    print(f"  denylist: {', '.join(sorted(DEAD_PROXY_HOSTS))}")
    for tid in touched[:40]:
        print(f"  - {tid}")
    if len(touched) > 40:
        print(f"  … +{len(touched) - 40} more")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
