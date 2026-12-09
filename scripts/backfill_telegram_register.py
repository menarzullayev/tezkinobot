#!/usr/bin/env python3
"""Re-register migrated titles from state.jsonl (fixes source_type=proxy drift)."""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, f"{str(REPO)}/core/src")

from core.services.telegram_migration.register import register_telegram_title  # noqa: E402
from core.services.telegram_migration.state import JobStatus, StateStore  # noqa: E402

DEFAULT_STATE = REPO / "data/migration/telegram/state.jsonl"
DEFAULT_DB = REPO / "platform/backend/data/tezkino.db"
DEFAULT_API = os.environ.get("API_BASE", "http://127.0.0.1:8100").rstrip("/")
STORAGE_CHAT = -1003925522438


def _message_ids(record) -> dict[str, int]:
    out: dict[str, int] = {}
    for q, qr in (record.qualities or {}).items():
        if qr.message_id:
            out[str(q)] = int(qr.message_id)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--platform-db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--api-base", default=DEFAULT_API)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--include-failed",
        action="store_true",
        help="also register failed rows that already have telegram message ids",
    )
    args = parser.parse_args()

    token = os.environ.get("ADMIN_TOKEN", "").strip()
    if not token and not args.dry_run:
        print("ADMIN_TOKEN required", file=sys.stderr)
        return 1

    store = StateStore(args.state)
    records = store.load_all()
    ok = skip = fail = 0

    con = sqlite3.connect(args.platform_db) if args.platform_db.is_file() else None

    for tid, rec in sorted(records.items()):
        variants = _message_ids(rec)
        if not variants:
            continue
        if rec.status == JobStatus.DONE or (
            args.include_failed and rec.status == JobStatus.FAILED
        ):
            pass
        else:
            continue

        source_type = None
        if con is not None:
            row = con.execute(
                "SELECT source_type FROM public_titles WHERE tezkino_id = ?",
                (tid,),
            ).fetchone()
            source_type = row[0] if row else None

        if source_type == "telegram" and rec.status == JobStatus.DONE:
            skip += 1
            continue

        print(f"register {tid} variants={variants} (was {source_type or 'missing'})")
        if args.dry_run:
            ok += 1
            continue
        try:
            register_telegram_title(
                api_base=args.api_base,
                admin_token=token,
                tezkino_id=tid,
                telegram_variants=variants,
                title=rec.title or None,
                chat_id=STORAGE_CHAT,
            )
            ok += 1
        except Exception as exc:  # noqa: BLE001
            print(f"  FAIL {tid}: {exc}", file=sys.stderr)
            fail += 1

    if con is not None:
        con.close()

    print(f"done: ok={ok} skipped={skip} failed={fail}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
