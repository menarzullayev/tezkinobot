#!/usr/bin/env python3
"""Register POC film as-18427 with multi-quality telegram_variants (local admin API)."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_API = os.environ.get("ADMIN_API", "http://127.0.0.1:8100").rstrip("/")
POC = {
    "id": "as-18427",
    "messageId": 4,
    "telegramVariants": {"480p": 3, "720p": 4, "1080p": 5},
    "title": "O'rgimchak odam: Yangi kun",
    "duration": 8641,
}


def main() -> None:
    token = os.environ.get("ADMIN_TOKEN", "").strip()
    if not token:
        print("ADMIN_TOKEN required", file=sys.stderr)
        sys.exit(1)
    body = json.dumps(POC).encode()
    req = urllib.request.Request(
        f"{DEFAULT_API}/v1/admin/register",
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        print(exc.read().decode(), file=sys.stderr)
        sys.exit(exc.code)
    print(json.dumps(data, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
