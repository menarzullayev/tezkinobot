#!/usr/bin/env python3
"""Rename bridge ids ``am-{id}`` → ``as-{id}`` in core + platform stores (2026-08 UX).

Idempotent: rows already ``as-*`` are skipped. Safe to interrupt and re-run.

Usage (from repo root):
  python3 scripts/migrate_bridge_id_prefix.py --dry-run
  python3 scripts/migrate_bridge_id_prefix.py
  python3 scripts/migrate_bridge_id_prefix.py --core-db platform/backend/data/core.db \\
      --platform-db platform/backend/data/tezkino.db
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_CORE = REPO / "platform/backend/data/core.db"
DEFAULT_PLATFORM = REPO / "platform/backend/data/tezkino.db"
DEFAULT_STATE = REPO / "data/migration/telegram/state.jsonl"

OLD = "am-"
NEW = "as-"


def _replace_slug(value: str | None) -> str | None:
    if value and value.startswith(OLD):
        return NEW + value[len(OLD) :]
    return value


def migrate_core(con: sqlite3.Connection, *, dry_run: bool) -> int:
    rows = con.execute(
        "SELECT id, custom_code FROM mediacontent WHERE custom_code LIKE ?",
        (f"{OLD}%",),
    ).fetchall()
    if not dry_run:
        con.execute(
            "UPDATE mediacontent SET custom_code = ? || substr(custom_code, ?) "
            "WHERE custom_code LIKE ?",
            (NEW, len(OLD) + 1, f"{OLD}%"),
        )
        con.commit()
    return len(rows)


def migrate_platform(con: sqlite3.Connection, *, dry_run: bool) -> int:
    rows = con.execute(
        "SELECT tezkino_id FROM public_titles WHERE tezkino_id LIKE ?",
        (f"{OLD}%",),
    ).fetchall()
    if not dry_run:
        con.execute(
            "UPDATE public_titles SET tezkino_id = ? || substr(tezkino_id, ?) "
            "WHERE tezkino_id LIKE ?",
            (NEW, len(OLD) + 1, f"{OLD}%"),
        )
        con.commit()
    return len(rows)


def migrate_state(path: Path, *, dry_run: bool) -> int:
    if not path.is_file():
        return 0
    lines = path.read_text(encoding="utf-8").splitlines()
    changed = 0
    out: list[str] = []
    for line in lines:
        if not line.strip():
            continue
        data = json.loads(line)
        tid = data.get("tezkino_id")
        new_tid = _replace_slug(tid)
        if new_tid != tid:
            data["tezkino_id"] = new_tid
            changed += 1
        out.append(json.dumps(data, ensure_ascii=False))
    if changed and not dry_run:
        path.write_text("\n".join(out) + ("\n" if out else ""), encoding="utf-8")
    return changed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core-db", type=Path, default=DEFAULT_CORE)
    parser.add_argument("--platform-db", type=Path, default=DEFAULT_PLATFORM)
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    core_con = sqlite3.connect(args.core_db)
    plat_con = sqlite3.connect(args.platform_db)
    try:
        n_core = migrate_core(core_con, dry_run=args.dry_run)
        n_plat = migrate_platform(plat_con, dry_run=args.dry_run)
    finally:
        core_con.close()
        plat_con.close()

    n_state = migrate_state(args.state, dry_run=args.dry_run)
    mode = "dry-run" if args.dry_run else "applied"
    print(
        f"{mode}: core mediacontent={n_core} · platform public_titles={n_plat} · state lines={n_state}"
    )


if __name__ == "__main__":
    main()
