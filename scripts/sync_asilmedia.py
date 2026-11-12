#!/usr/bin/env python3
"""AsilMedia → Tezkino sync pipeline.

Runs incremental crawl (RSS + top category pages + detail enrich), then idempotent ingest
into core + platform SQLite stores.

Usage:
  python3 scripts/sync_asilmedia.py                  # incremental crawl + ingest
  python3 scripts/sync_asilmedia.py --pages 5
  python3 scripts/sync_asilmedia.py --crawl-only
  python3 scripts/sync_asilmedia.py --ingest-only
  python3 scripts/sync_asilmedia.py --full-listing-new-cats   # one-shot: zarfilm + movies-in-english

Intended for systemd user timer (every 24h — see deploy/systemd/tezkino-asilmedia-sync.timer).
Logs to data/asilmedia/sync.log when stdout is redirected; writes data/asilmedia/last_sync.json.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SCRIPTS = _ROOT / "scripts"
_DATA = _ROOT / "data" / "asilmedia"
_PYTHON = sys.executable


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def run(cmd: list[str], *, cwd: Path = _ROOT) -> int:
    print(f"\n$ {' '.join(cmd)}", flush=True)
    proc = subprocess.run(cmd, cwd=str(cwd), check=False)
    return proc.returncode


def main() -> int:
    ap = argparse.ArgumentParser(description="AsilMedia incremental sync → Tezkino DB")
    ap.add_argument(
        "--pages", type=int, default=3, help="Top pages per category to re-scan"
    )
    ap.add_argument("--limit-streams", type=int, default=None)
    ap.add_argument("--crawl-only", action="store_true")
    ap.add_argument("--ingest-only", action="store_true")
    ap.add_argument(
        "--full-listing-new-cats",
        action="store_true",
        help="Full-list zarfilm + movies-in-english (one-shot bootstrap), then enrich + ingest",
    )
    ap.add_argument("--dry-run-ingest", action="store_true")
    ap.add_argument(
        "--db-url",
        default=None,
        help="Platform DB URL (default: backend settings / relative sqlite)",
    )
    ap.add_argument("--core-db-url", default=None)
    args = ap.parse_args()

    _DATA.mkdir(parents=True, exist_ok=True)
    started = utc_now()
    mode = "full_listing_new_cats" if args.full_listing_new_cats else "incremental"
    print(f"Tezkino AsilMedia SYNC start {started} mode={mode}", flush=True)

    def write_report(*, crawl_rc: int, ingest_rc: int | None) -> None:
        report = {
            "started_at": started,
            "finished_at": utc_now(),
            "crawl_rc": crawl_rc,
            "ingest_rc": ingest_rc,
            "mode": mode,
            "pages": args.pages if not args.full_listing_new_cats else None,
        }
        (_DATA / "last_sync.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)

    crawl_rc = 0
    if not args.ingest_only:
        if args.full_listing_new_cats:
            # Bootstrap missing categories into catalog.json (listing only), then enrich pending
            crawl_rc = run(
                [
                    _PYTHON,
                    str(_SCRIPTS / "crawl_asilmedia.py"),
                    "--listing-only",
                    "--categories",
                    "zarfilm,movies-in-english",
                ]
            )
            if crawl_rc != 0:
                print(f"listing new cats failed rc={crawl_rc}", flush=True)
                write_report(crawl_rc=crawl_rc, ingest_rc=None)
                return crawl_rc
            # enrich anything not yet enriched (includes new cats + any stale flags)
            enrich_cmd = [
                _PYTHON,
                str(_SCRIPTS / "crawl_asilmedia.py"),
                "--streams-only",
            ]
            if args.limit_streams is not None:
                enrich_cmd += ["--limit-streams", str(args.limit_streams)]
            crawl_rc = run(enrich_cmd)
        else:
            crawl_cmd = [
                _PYTHON,
                str(_SCRIPTS / "crawl_asilmedia.py"),
                "--incremental",
                "--pages",
                str(args.pages),
            ]
            if args.limit_streams is not None:
                crawl_cmd += ["--limit-streams", str(args.limit_streams)]
            crawl_rc = run(crawl_cmd)

        if crawl_rc != 0:
            print(f"crawl failed rc={crawl_rc}", flush=True)
            write_report(crawl_rc=crawl_rc, ingest_rc=None)
            return crawl_rc

    if args.crawl_only:
        print("crawl-only: skipping ingest", flush=True)
        write_report(crawl_rc=crawl_rc, ingest_rc=None)
        return 0

    # Ingest against platform/backend working dir so relative sqlite paths resolve
    backend = _ROOT / "platform" / "backend"
    ingest_cmd = [_PYTHON, str(_SCRIPTS / "ingest_asilmedia.py")]
    if args.dry_run_ingest:
        ingest_cmd.append("--dry-run")
    db_url = args.db_url or f"sqlite+aiosqlite:///{backend / 'data' / 'tezkino.db'}"
    core_db_url = (
        args.core_db_url or f"sqlite+aiosqlite:///{backend / 'data' / 'core.db'}"
    )
    ingest_cmd += ["--db-url", db_url, "--core-db-url", core_db_url]

    ingest_rc = run(ingest_cmd, cwd=backend)
    write_report(crawl_rc=crawl_rc, ingest_rc=ingest_rc)
    return 0 if ingest_rc == 0 else ingest_rc


if __name__ == "__main__":
    raise SystemExit(main())
