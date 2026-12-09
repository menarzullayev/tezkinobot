#!/usr/bin/env python3
"""Update POC storage posts (msg #3–5) to rich + TOON v:1 captions."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, f"{str(REPO)}/core/src")

from core.services.toon_caption_meta import build_storage_caption  # noqa: E402

DEFAULT_API = os.environ.get("API_BASE", "http://127.0.0.1:8100").rstrip("/")
POC_MESSAGES = {
    "480p": 3,
    "720p": 4,
    "1080p": 5,
}
FILE_SIZES = {
    "480p": 737907759,
    "720p": 1224484406,
    "1080p": 2740153294,
}
DURATION = 8641


def _fetch_film(api_base: str, tezkino_id: str) -> dict:
    nid = int(tezkino_id.split("-", 1)[1])
    req = urllib.request.Request(
        f"{api_base}/api/catalog/code/{nid}",
        headers={"Accept": "application/json", "User-Agent": "tezkino-poc-edit/1.0"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tezkino-id", default="as-18427")
    parser.add_argument("--api-base", default=DEFAULT_API)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--quality", choices=list(POC_MESSAGES.keys()), action="append")
    args = parser.parse_args()

    film = _fetch_film(args.api_base, args.tezkino_id)
    qualities = args.quality or list(POC_MESSAGES.keys())
    out_dir = Path("/tmp/tezkino-poc-as-18427/captions")
    out_dir.mkdir(parents=True, exist_ok=True)

    for q in qualities:
        msg_id = POC_MESSAGES[q]
        caption = build_storage_caption(
            film,
            quality=q,
            file_size=FILE_SIZES[q],
            duration_sec=DURATION,
            msg_id=msg_id,
        )
        cap_path = out_dir / f"{q}.html"
        cap_path.write_text(caption, encoding="utf-8")
        print(f"=== {q} → msg #{msg_id} ({len(caption)} chars) ===")
        print(caption[:400] + ("…" if len(caption) > 400 else ""))
        if args.dry_run:
            continue
        subprocess.run(
            [
                "python3",
                str(REPO / "scripts/poc_upload.py"),
                "--edit",
                str(msg_id),
                "--html",
                f"@{cap_path}",
            ],
            check=True,
        )
        print(f"  updated msg #{msg_id}")


if __name__ == "__main__":
    main()
