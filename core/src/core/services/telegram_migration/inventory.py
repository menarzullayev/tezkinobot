"""List proxy-backed titles eligible for Telegram storage migration."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from core.services.telegram_migration.proxy_urls import pick_proxy_variants


@dataclass(frozen=True, slots=True)
class MigrationCandidate:
    tezkino_id: str
    title: str | None
    variant_count: int


def proxy_urls_all_dead_local(stream_url: str | None, stream_variants_json: str | None) -> bool:
    urls: list[str] = []
    if isinstance(stream_url, str) and stream_url.strip():
        urls.append(stream_url.strip())
    if stream_variants_json:
        try:
            import json

            parsed = json.loads(stream_variants_json)
            if isinstance(parsed, dict):
                urls.extend(u for u in parsed.values() if isinstance(u, str) and u.strip())
        except TypeError, ValueError:
            pass
    if not urls:
        return True
    from core.services.telegram_migration.proxy_urls import is_dead_proxy_url

    return all(is_dead_proxy_url(u) for u in urls)


def list_candidates(
    platform_db: Path,
    *,
    tezkino_ids: Iterable[str] | None = None,
    include_telegram: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> list[MigrationCandidate]:
    """Return proxy titles with at least one live stream variant."""
    if not platform_db.is_file():
        return []
    ids_filter = {str(i) for i in tezkino_ids} if tezkino_ids else None
    con = sqlite3.connect(platform_db)
    try:
        cols = {row[1] for row in con.execute("PRAGMA table_info(public_titles)").fetchall()}
        has_tg_var = "telegram_variants" in cols
        select = (
            "SELECT tezkino_id, title, source_type, stream_url, stream_variants"  # noqa: S608
            + (", telegram_variants" if has_tg_var else ", NULL AS telegram_variants")
            + " FROM public_titles WHERE is_active = 1 ORDER BY tezkino_id"
        )
        rows = con.execute(select).fetchall()
    finally:
        con.close()

    out: list[MigrationCandidate] = []
    for tezkino_id, title, source_type, stream_url, stream_variants, telegram_variants in rows:
        tid = str(tezkino_id)
        if ids_filter is not None and tid not in ids_filter:
            continue
        if source_type == "telegram" and not include_telegram:
            continue
        if source_type == "telegram" and telegram_variants:
            continue  # already migrated with variants
        if proxy_urls_all_dead_local(stream_url, stream_variants):
            continue
        variants = pick_proxy_variants(stream_variants)
        if not variants and stream_url and not proxy_urls_all_dead_local(stream_url, None):
            variants = {"720p": str(stream_url)}
        if not variants:
            continue
        out.append(MigrationCandidate(tid, title, len(variants)))

    if offset:
        out = out[offset:]
    if limit is not None:
        out = out[:limit]
    return out
