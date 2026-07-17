"""Seed the catalog with demo content via the Admin API (ADR-008). Idempotent (409 => already exists).

Demo/dev data so the cinema surface has something to show; real content comes from the AsilMedia ingest.
Usage:  API_BASE=http://localhost:8000  ADMIN_TOKEN=<token>  python3 scripts/seed_catalog.py
"""

import json
import os
import urllib.error
import urllib.request

API = os.environ.get("API_BASE", "http://localhost:8000").rstrip("/")
TOKEN = os.environ.get("ADMIN_TOKEN", "")

TITLES = [
    {
        "content_type": "movie",
        "numeric_id": 1001,
        "title": "Kalaxari tuzog'i",
        "description": "O'zbek-hamkorlikdagi sarguzasht filmi.",
        "genre": "Sarguzasht",
        "release_year": 2023,
        "country": "O'zbekiston",
        "rating": 8.4,
        "is_published": True,
    },
    {
        "content_type": "movie",
        "numeric_id": 1002,
        "title": "Sunmas yulduzlar",
        "description": "Tarixiy drama.",
        "genre": "Drama",
        "release_year": 2022,
        "country": "O'zbekiston",
        "rating": 7.9,
        "is_published": True,
    },
    {
        "content_type": "movie",
        "numeric_id": 1003,
        "title": "Tog'lar ortidagi shahar",
        "description": "Zamonaviy triller.",
        "genre": "Triller",
        "release_year": 2024,
        "country": "O'zbekiston",
        "rating": 8.1,
        "is_published": True,
    },
    {
        "content_type": "series",
        "numeric_id": 2001,
        "title": "Mahalla hikoyalari",
        "description": "Kundalik hayot seriali.",
        "genre": "Komediya",
        "release_year": 2023,
        "country": "O'zbekiston",
        "rating": 8.0,
        "season_count": 2,
        "episode_count": 24,
        "is_published": True,
    },
    {
        "content_type": "series",
        "numeric_id": 2002,
        "title": "Sirli oro",
        "description": "Detektiv serial.",
        "genre": "Detektiv",
        "release_year": 2024,
        "country": "O'zbekiston",
        "rating": 8.6,
        "season_count": 1,
        "episode_count": 12,
        "is_published": True,
    },
    {
        "content_type": "cartoon",
        "numeric_id": 3001,
        "title": "Alpomish bolalar uchun",
        "description": "Milliy multfilm.",
        "genre": "Multfilm",
        "release_year": 2021,
        "country": "O'zbekiston",
        "rating": 7.5,
        "is_animated_series": False,
        "is_published": True,
    },
]


def _post(payload: dict) -> int:
    req = urllib.request.Request(
        f"{API}/api/admin/catalog",
        method="POST",
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {TOKEN}",
        },
    )
    try:
        return urllib.request.urlopen(req, timeout=10).status
    except urllib.error.HTTPError as e:
        return e.code


def main() -> None:
    if not TOKEN:
        raise SystemExit("ADMIN_TOKEN env is required")
    created = existed = failed = 0
    for t in TITLES:
        code = _post(t)
        if code == 201:
            created += 1
        elif code == 409:
            existed += 1
        else:
            failed += 1
            print(f"  ! numeric_id={t['numeric_id']} -> HTTP {code}")
    print(
        f"seed_catalog: {created} created, {existed} already existed, {failed} failed (of {len(TITLES)})"
    )
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
