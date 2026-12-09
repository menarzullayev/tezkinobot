#!/usr/bin/env python3
"""POC: proxy film → Telegram storage upload + register (as-18427 first).

Orchestrates the migration proof:
  1. Load catalog + platform stream variants for a tezkino_id
  2. Build TOON captions (tid + nid + q + direct code)
  3. (apply) download → transcode if >4GB → upload via MTProto session
  4. POST /v1/admin/register for default quality (720p) on tezkino_id bridge

Dry-run prints the plan without network I/O beyond catalog API.

Usage:
  python3 scripts/poc_telegram_upload.py --tezkino-id as-18427 --dry-run
  API_BASE=https://api.bugvector.uz ADMIN_TOKEN=... python3 scripts/poc_telegram_upload.py --tezkino-id as-18427 --register-only --message-id 12345
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, f"{os.path.dirname(os.path.dirname(os.path.abspath(__file__)))}/core/src")

from core.services.toon_caption_meta import build_storage_caption  # noqa: E402

DEFAULT_API = os.environ.get("API_BASE", "https://api.bugvector.uz").rstrip("/")
DEFAULT_CORE_DB = Path(__file__).resolve().parents[1] / "platform/backend/data/core.db"
DEFAULT_PLATFORM_DB = (
    Path(__file__).resolve().parents[1] / "platform/backend/data/tezkino.db"
)
QUALITIES = ("480p", "720p", "1080p")


@dataclass
class PocPlan:
    tezkino_id: str
    numeric_id: int
    title: str
    direct_code: str
    variants: dict[str, str]
    captions: dict[str, str]


def _http_json(url: str) -> dict:
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "tezkino-poc-upload/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def _fetch_film(api_base: str, tezkino_id: str) -> dict:
    if tezkino_id.startswith(BRIDGE_ID_PREFIX):
        nid = int(tezkino_id.split("-", 1)[1])
        return _http_json(f"{api_base}/api/catalog/code/{nid}")
    detail = _http_json(f"{api_base}/api/catalog/search?q={tezkino_id}&limit=20")
    items = detail.get("items") or []
    film = next((i for i in items if i.get("custom_code") == tezkino_id), None)
    if film is None:
        raise SystemExit(f"film not found for {tezkino_id!r}")
    return film


def _load_variants(platform_db: Path, tezkino_id: str) -> dict[str, str]:
    import sqlite3

    if not platform_db.is_file():
        return {}
    con = sqlite3.connect(platform_db)
    try:
        row = con.execute(
            "SELECT stream_variants FROM public_titles WHERE tezkino_id = ?",
            (tezkino_id,),
        ).fetchone()
    finally:
        con.close()
    if not row or not row[0]:
        return {}
    data = json.loads(row[0])
    out: dict[str, str] = {}
    for key, url in data.items():
        base = key.split("-", 1)[0].lower()
        if base in QUALITIES and base not in out:
            out[base] = url
    return out


def build_plan(tezkino_id: str, *, api_base: str, platform_db: Path) -> PocPlan:
    film = _fetch_film(api_base, tezkino_id)
    if film.get("custom_code") and film["custom_code"] != tezkino_id:
        raise SystemExit(f"custom_code mismatch: {film.get('custom_code')!r}")

    numeric_id = int(film["numeric_id"])
    direct_code = film.get("direct_code")
    if not direct_code:
        raise SystemExit(
            f"direct_code missing — run backfill first (numeric_id={numeric_id})"
        )

    variants = _load_variants(platform_db, tezkino_id)
    size_by_q = {"480p": 737907759, "720p": 1224484406, "1080p": 2740153294}
    captions = {
        q: build_storage_caption(
            film,
            quality=q,
            file_size=size_by_q.get(q, 0),
            duration_sec=8641,
            core_db=DEFAULT_CORE_DB,
        )
        for q in QUALITIES
        if q in variants
    }
    return PocPlan(
        tezkino_id=tezkino_id,
        numeric_id=numeric_id,
        title=str(film.get("title") or tezkino_id),
        direct_code=str(direct_code),
        variants=variants,
        captions=captions,
    )


def register_title(
    *,
    api_base: str,
    admin_token: str,
    tezkino_id: str,
    message_id: int,
    chat_id: int | None = None,
) -> dict:
    body: dict = {"id": tezkino_id, "messageId": message_id}
    if chat_id is not None:
        body["chatId"] = chat_id
    data = json.dumps(body).encode()
    req = urllib.request.Request(
        f"{api_base}/v1/admin/register",
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {admin_token}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tezkino-id", default="as-18427")
    parser.add_argument("--api-base", default=DEFAULT_API)
    parser.add_argument("--platform-db", type=Path, default=DEFAULT_PLATFORM_DB)
    parser.add_argument("--dry-run", action="store_true", help="print plan only")
    parser.add_argument(
        "--register-only", action="store_true", help="skip upload; register message id"
    )
    parser.add_argument(
        "--message-id", type=int, help="storage channel message id (720p default)"
    )
    args = parser.parse_args()

    try:
        plan = build_plan(
            args.tezkino_id, api_base=args.api_base, platform_db=args.platform_db
        )
    except urllib.error.URLError as exc:
        raise SystemExit(f"API error: {exc}") from exc

    print(f"POC plan · {plan.title}")
    print(f"  tezkino_id   : {plan.tezkino_id}")
    print(f"  numeric_id   : {plan.numeric_id}")
    print(f"  direct_code  : {plan.direct_code}")
    print(f"  variants     : {', '.join(plan.variants) or '(none in platform DB)'}")
    for q, cap in plan.captions.items():
        print(f"  caption {q:5} : {len(cap)} chars")
        if args.dry_run:
            print(cap[:500] + ("…" if len(cap) > 500 else ""))

    if args.dry_run and not args.register_only:
        print("\n(dry-run — upload/register skipped)")
        return

    if args.register_only:
        token = os.environ.get("ADMIN_TOKEN", "").strip()
        if not token:
            parser.error("ADMIN_TOKEN required for --register-only")
        if args.message_id is None:
            parser.error("--message-id required for --register-only")
        result = register_title(
            api_base=args.api_base,
            admin_token=token,
            tezkino_id=plan.tezkino_id,
            message_id=args.message_id,
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return

    print("\nNext: upload each quality to storage with TOON caption, then:")
    print(
        f"  ADMIN_TOKEN=... python3 scripts/poc_telegram_upload.py "
        f"--tezkino-id {plan.tezkino_id} --register-only --message-id <720p_msg_id>"
    )


if __name__ == "__main__":
    main()
