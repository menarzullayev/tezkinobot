"""Build per-film migration plan (catalog API + platform DB)."""

from __future__ import annotations

import json
import sqlite3
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.constants.bridge_id import parse_bridge_numeric_id
from core.services.telegram_migration.constants import CANONICAL_QUALITIES
from core.services.telegram_migration.proxy_urls import pick_proxy_variants
from core.services.toon_caption_meta import build_storage_caption


@dataclass(frozen=True, slots=True)
class FilmPlan:
    tezkino_id: str
    numeric_id: int
    title: str
    direct_code: str
    duration_sec: int
    variants: dict[str, str]  # quality → proxy URL

    def qualities(self) -> tuple[str, ...]:
        return tuple(q for q in CANONICAL_QUALITIES if q in self.variants)


def http_json(url: str, *, timeout: int = 30) -> dict[str, Any]:
    req = urllib.request.Request(  # noqa: S310
        url,
        headers={"Accept": "application/json", "User-Agent": "tezkino-batch-migrate/1.0"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        payload: dict[str, Any] = json.loads(resp.read().decode())
        return payload


def fetch_film(api_base: str, tezkino_id: str) -> dict[str, Any]:
    nid = parse_bridge_numeric_id(tezkino_id)
    if nid is not None:
        return http_json(f"{api_base.rstrip('/')}/api/catalog/code/{nid}")
    detail = http_json(f"{api_base.rstrip('/')}/api/catalog/search?q={tezkino_id}&limit=20")
    items = detail.get("items") or []
    film: dict[str, Any] | None = next(
        (i for i in items if i.get("custom_code") == tezkino_id), None
    )
    if film is None:
        raise LookupError(f"film not found: {tezkino_id}")
    return film


def load_proxy_variants(platform_db: Path, tezkino_id: str) -> dict[str, str]:
    if not platform_db.is_file():
        return {}
    con = sqlite3.connect(platform_db)
    try:
        row = con.execute(
            "SELECT stream_variants, stream_url FROM public_titles WHERE tezkino_id = ?",
            (tezkino_id,),
        ).fetchone()
    finally:
        con.close()
    if not row:
        return {}
    variants = pick_proxy_variants(row[0])
    if not variants and row[1]:
        variants = pick_proxy_variants(json.dumps({"720p": row[1]}))
    return variants


def duration_from_film(film: dict[str, Any]) -> int:
    props = film.get("properties") if isinstance(film.get("properties"), dict) else {}
    text = props.get("duration_text") if props else None
    if isinstance(text, str) and text.strip():
        import re

        low = text.lower()
        hours = minutes = 0
        if m := re.search(r"(\d+)\s*soat", low):
            hours = int(m.group(1))
        if m := re.search(r"(\d+)\s*min", low):
            minutes = int(m.group(1))
        if hours or minutes:
            return hours * 3600 + minutes * 60
        digits = "".join(ch for ch in text if ch.isdigit())
        if digits:
            n = int(digits)
            if n > 0:
                return n * 60 if "min" in low or n < 500 else n
    return 0


def load_platform_duration(platform_db: Path, tezkino_id: str) -> int:
    if not platform_db.is_file():
        return 0
    con = sqlite3.connect(platform_db)
    try:
        row = con.execute(
            "SELECT duration FROM public_titles WHERE tezkino_id = ?",
            (tezkino_id,),
        ).fetchone()
    finally:
        con.close()
    return int(row[0]) if row and row[0] else 0


def build_plan(
    tezkino_id: str,
    *,
    api_base: str,
    platform_db: Path,
    core_db: Path,
) -> FilmPlan:
    film = fetch_film(api_base, tezkino_id)
    numeric_id = int(film["numeric_id"])
    direct_code = film.get("direct_code")
    if not direct_code:
        raise ValueError(f"direct_code missing for {tezkino_id} — run content_codes backfill")
    variants = load_proxy_variants(platform_db, tezkino_id)
    if not variants:
        raise ValueError(f"no live proxy variants for {tezkino_id}")
    dur = duration_from_film(film) or load_platform_duration(platform_db, tezkino_id)
    return FilmPlan(
        tezkino_id=tezkino_id,
        numeric_id=numeric_id,
        title=str(film.get("title") or tezkino_id),
        direct_code=str(direct_code),
        duration_sec=dur,
        variants=variants,
    )


def build_caption(
    film_api_payload: dict[str, Any],
    *,
    quality: str,
    file_size: int,
    duration_sec: int,
    core_db: Path,
    message_id: int | None = None,
) -> str:
    return build_storage_caption(
        film_api_payload,
        quality=quality,
        file_size=file_size,
        duration_sec=duration_sec,
        core_db=core_db,
        msg_id=message_id,
    )
