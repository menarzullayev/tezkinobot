#!/usr/bin/env python3
"""Batch migrate AsilMedia proxy titles → Telegram storage (ADR-027).

Professional ops: inventory · resume state · phased run · structured logging.

Examples:
  # List candidates (proxy + live CDN)
  python3 scripts/batch_telegram_migrate.py inventory --limit 20

  # Dry-run plan for one film
  python3 scripts/batch_telegram_migrate.py run --tezkino-id as-18427 --dry-run

  # Migrate first 5 (download + upload + register)
  ADMIN_TOKEN=... API_BASE=http://127.0.0.1:8100 \\
    python3 scripts/batch_telegram_migrate.py run --limit 5

  # Resume batch (skip status=done in state file)
  python3 scripts/batch_telegram_migrate.py run --limit 100 --resume

  # Status summary
  python3 scripts/batch_telegram_migrate.py status
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, f"{str(REPO)}/core/src")

from core.services.telegram_migration.constants import (  # noqa: E402
    CANONICAL_QUALITIES,
    DEFAULT_STATE_PATH,
    DEFAULT_WORK_ROOT,
)
from core.services.telegram_migration.inventory import list_candidates  # noqa: E402
from core.services.telegram_migration.pipeline import (
    MigrationConfig,
    run_batch,
    run_one,
)  # noqa: E402
from core.services.telegram_migration.state import JobStatus, StateStore  # noqa: E402

DEFAULT_API = os.environ.get("API_BASE", "http://127.0.0.1:8100").rstrip("/")
DEFAULT_PLATFORM_DB = REPO / "platform/backend/data/tezkino.db"
DEFAULT_CORE_DB = REPO / "platform/backend/data/core.db"


def _configure_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s · %(message)s",
        datefmt="%H:%M:%S",
    )


def cmd_inventory(args: argparse.Namespace) -> int:
    items = list_candidates(
        args.platform_db,
        tezkino_ids=args.tezkino_id,
        limit=args.limit,
        offset=args.offset,
    )
    print(f"candidates: {len(items)}")
    for c in items:
        print(f"  {c.tezkino_id:20} variants={c.variant_count}  {c.title or ''}")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    store = StateStore(args.state)
    summary = store.summary()
    if not summary:
        print("no state yet")
        return 0
    total = sum(summary.values())
    print(f"state: {args.state} ({total} films)")
    for status, count in sorted(summary.items()):
        print(f"  {status:12} {count}")
    return 0


def _resolve_ids(args: argparse.Namespace) -> list[str]:
    if args.tezkino_id:
        return list(args.tezkino_id)
    items = list_candidates(
        args.platform_db,
        limit=args.limit,
        offset=args.offset,
    )
    ids = [c.tezkino_id for c in items]
    if args.resume:
        store = StateStore(args.state)
        done = {
            tid for tid, rec in store.load_all().items() if rec.status == JobStatus.DONE
        }
        ids = [i for i in ids if i not in done]
    return ids


def cmd_run(args: argparse.Namespace) -> int:
    ids = _resolve_ids(args)
    if not ids:
        print("nothing to run")
        return 0
    qualities = tuple(q for q in CANONICAL_QUALITIES if q in args.qualities)
    cfg = MigrationConfig(
        api_base=args.api_base,
        admin_token=os.environ.get("ADMIN_TOKEN", "").strip(),
        platform_db=args.platform_db,
        core_db=args.core_db,
        state_path=args.state,
        work_root=args.work,
        storage_chat_id=args.storage_chat,
        upload_account=args.upload_account,
        qualities=qualities,
        dry_run=args.dry_run,
        download_only=args.download_only,
        upload_only=args.upload_only,
        register_only=args.register_only,
        skip_done=args.resume,
        sleep_sec=args.sleep,
        aria2_connections=args.aria2_connections,
        allow_transcode=args.allow_transcode,
    )
    store = StateStore(cfg.state_path)
    if len(ids) == 1:
        rec = run_one(cfg, ids[0], store)
        print(
            f"{rec.tezkino_id}: {rec.status.value}"
            + (f" — {rec.error}" if rec.error else "")
        )
        if args.dry_run:
            return 0
        return 0 if rec.status == JobStatus.DONE else 1
    results = run_batch(cfg, ids, store)
    ok = sum(1 for r in results if r.status == JobStatus.DONE)
    fail = sum(1 for r in results if r.status == JobStatus.FAILED)
    print(f"batch complete: done={ok} failed={fail} total={len(results)}")
    if args.dry_run:
        return 0
    return 0 if fail == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default=DEFAULT_API)
    parser.add_argument("--platform-db", type=Path, default=DEFAULT_PLATFORM_DB)
    parser.add_argument("--core-db", type=Path, default=DEFAULT_CORE_DB)
    parser.add_argument("--state", type=Path, default=REPO / DEFAULT_STATE_PATH)
    parser.add_argument("--work", type=Path, default=REPO / DEFAULT_WORK_ROOT)
    parser.add_argument("--storage-chat", type=int, default=-1003925522438)
    parser.add_argument(
        "--upload-account",
        default=os.environ.get("TELEGRAM_UPLOAD_ACCOUNT", "saidakbar"),
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_inv = sub.add_parser("inventory", help="list proxy titles ready to migrate")
    p_inv.add_argument("--limit", type=int)
    p_inv.add_argument("--offset", type=int, default=0)
    p_inv.add_argument("--tezkino-id", action="append")
    p_inv.set_defaults(func=cmd_inventory)

    p_st = sub.add_parser("status", help="summarize state.jsonl")
    p_st.set_defaults(func=cmd_status)

    p_run = sub.add_parser("run", help="run migration for one or many titles")
    p_run.add_argument(
        "--tezkino-id", action="append", help="repeatable; default = inventory order"
    )
    p_run.add_argument("--limit", type=int, default=1)
    p_run.add_argument("--offset", type=int, default=0)
    p_run.add_argument(
        "--resume",
        action="store_true",
        help="skip done + skip already-finished in state",
    )
    p_run.add_argument("--dry-run", action="store_true")
    p_run.add_argument("--download-only", action="store_true")
    p_run.add_argument("--upload-only", action="store_true")
    p_run.add_argument("--register-only", action="store_true")
    p_run.add_argument(
        "--qualities",
        nargs="+",
        default=list(CANONICAL_QUALITIES),
        choices=list(CANONICAL_QUALITIES),
    )
    p_run.add_argument(
        "--sleep", type=float, default=2.0, help="pause between films (rate limit)"
    )
    p_run.add_argument("--aria2-connections", type=int, default=16)
    p_run.add_argument(
        "--allow-transcode", action="store_true", help="ffmpeg 720p when file >4GB"
    )
    p_run.set_defaults(func=cmd_run)

    args = parser.parse_args()
    _configure_logging(args.verbose)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
