#!/usr/bin/env python3
"""AsilMedia ingest transformer — ADR-013 Faza 1b.

Transforms the crawled `data/asilmedia/catalog.json` (READ-ONLY input) into catalog content served by
PROXY. Writes into BOTH stores per the ADR-012 A1 bridge convention:

  * core store    — a `MediaContent` (movie/series/cartoon) per title, via the core admin write layer
                    (`core.db.queries.admin_queries.create_content` / `update_content`).
  * platform store — a `PublicTitle` with `source_type='proxy'`, `stream_url=<best quality>` and
                    `tezkino_id == MediaContent.custom_code` (`as-<id>`). A film becomes watchable when
                    such a proxy row with a non-NULL `stream_url` exists (ADR-013 Faza 1a serving path).

The parse+transform layer is PURE (no DB) so it is unit-testable without a database; the DB write layer
is injected the two sessions (legacy pattern: standalone async funcs + session inject).

Idempotent: re-running does NOT duplicate. Core is upserted by `numeric_id` (pre-check → create or update),
platform by `tezkino_id`. Reports created / updated / skipped-no-stream / skipped-non-film / error counts.

Usage:
  python3 scripts/ingest_asilmedia.py --dry-run --limit 20      # transform + report, no DB writes
  python3 scripts/ingest_asilmedia.py --limit 100               # ingest first 100 valid records
  python3 scripts/ingest_asilmedia.py                           # full run (deploy/data op — real DBs)
  python3 scripts/ingest_asilmedia.py --db-url ... --core-db-url ...

Do NOT run the full 10K casually — that is a deploy/data operation against the real stores.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Union

#     run directly as a script. Under pytest the platform conftest already puts both on sys.path, so these
#     inserts are harmless no-ops there.
_ROOT = Path(__file__).resolve().parents[1]
_BACKEND = _ROOT / "platform" / "backend"
for _p in (str(_ROOT), str(_BACKEND)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
    if f"{_p}/core/src" not in sys.path:
        sys.path.insert(0, f"{_p}/core/src")

from core.constants.bridge_id import format_bridge_id  # noqa: E402

DEFAULT_CATALOG = _ROOT / "data" / "asilmedia" / "catalog.json"

# ---------------------------------------------------------------------------------------------------------
# Pure transform layer (NO DB — unit-testable)
# ---------------------------------------------------------------------------------------------------------

# Categories that are NOT films. A record whose categories are EXCLUSIVELY these is skipped (not watchable).
NON_FILM_CATEGORIES = frozenset({"dasturlar", "o-yinlar", "onlayn-tv"})

# Primary-category → display genre (short, sentence-case). Falls back to the raw slug for unknown categories.
GENRE_LABELS = {
    "tarjima_kinolar": "Tarjima",
    "multfilmlar_multiklar": "Multfilm",
    "serial": "Serial",
    "premyera": "Treyler",  # site nav: Treylerlar (Tez kunda)
    "rusfilm": "Rus film",
    "xorijfilm": "Xorij",
    "zarfilm": "Xorij",
    "movies-in-english": "Xorij",
}

# Prefer these over coarse category labels when already stored / derived.
_TAXONOMY_GENRES = frozenset(
    {
        "Jangari",
        "Komediya",
        "Triller",
        "Drama",
        "Oilaviy",
        "Multfilm",
        "Fantastika",
        "Ilmiy-fantastika",
        "Qo'rqinchli",
        "Melodrama",
        "Detektiv",
        "Tarixiy",
        "Sarguzasht",
        "Hujjatli",
        "Sport",
        "Musiqiy",
        "Fentezi",
    }
)

# Best-quality preference order; anything else falls back to the highest numeric-prefixed quality that has an
# http(s) URL (so `2160p`/`src1` still resolve deterministically).
QUALITY_ORDER = ("1080p", "720p", "480p", "360p")

_APOS = r"['’ʼ`‘]"  # straight ' + curly ’ + ʼ + ` + ‘

# First-token cut set: a real title is the leading text before the release year or the first SEO-noise token.
# Each alternative is wrapped by \b(?:...)\b so short tokens (hd, mp4) don't match inside longer words.
_CUT_ALTERNATIVES = (
    r"(?:19|20)\d{2}",  # release year
    r"uzbek(?:cha)?(?:\s+tilida)?",  # standalone "Uzbek" too, not only "Uzbek tilida"
    rf"o{_APOS}?zbek(?:cha)?(?:\s+tilida)?",
    r"(?:hind|rus|koreys|turk|xitoy|yapon|amerika|tailand)\s+kino",  # origin+"kino" SEO tail
    r"hind\s+tilida",
    r"tarjima",
    r"tas-?ix",
    r"full\s*hd",
    r"skachat",
    r"download",
    rf"prem[y{_APOS}]?era",
    r"multfilm(?:lar)?(?:\s+multiklar)?",
    r"barcha\s+qismlar",
    r"treyler",
    r"смотреть",  # смотреть
    r"онлайн",  # онлайн
    r"бесплатно",  # бесплатно
    r"asilmedia",
    r"mp4",
    r"hd",
    r"\d{3,4}p",  # 480p / 720p / 1080p / 360p …
)
_CUT_RE = re.compile(r"\b(?:" + "|".join(_CUT_ALTERNATIVES) + r")\b", re.IGNORECASE)

# Trailing single-word SEO tokens to strip from the fallback (first-6-words) path.
_TRAILING_SEO_RE = re.compile(
    rf"^(?:premyera|uzbek|o{_APOS}?zbek(?:cha)?|tilida|tarjima|kino|film[iy]?|serial[iy]?|hd|full|"
    r"skachat|download|mp4|retro|mosfilm|sssr|\d{3,4}p)$",
    re.IGNORECASE,
)

_TITLE_MAX = 255
_PUBLIC_TITLE_MAX = 500
_STREAM_URL_MAX = 2048
_POSTER_URL_MAX = (
    1024  # matches MediaContent.poster_url / MediaContentCreate max_length
)

_SEP_ALIASES = (" / ", " | ", " · ")  # primary name before alias separators


def clean_title(raw: str, year: Optional[int] = None) -> str:  # noqa: ARG001 (year reserved for callers)
    """Best-effort clean of a keyword-stuffed AsilMedia title → the leading real name.

    Strategy: prefer the primary name before an alias separator (` / `), then cut at the first release year OR
    SEO-noise token. If the result is too short, fall back to the first ~6 words of the raw title with trailing
    SEO tokens stripped. Imperfect cleaning is acceptable (raw kept in description; reactive admin/takedown).
    """
    raw = (raw or "").strip()
    if not raw:
        return ""

    text = raw
    for sep in _SEP_ALIASES:
        if sep in text:
            head = text.split(sep, 1)[0].strip()
            if len(head) >= 3:
                text = head
            break

    match = _CUT_RE.search(text)
    if match is not None:
        text = text[: match.start()]

    cleaned = _tidy(text)
    if len(cleaned) < 2:
        cleaned = _fallback_title(raw)

    return cleaned[:_TITLE_MAX].strip()


def _tidy(text: str) -> str:
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip(" -|/.,:;·")


def _fallback_title(raw: str) -> str:
    words = raw.split()[:6]
    while words and _TRAILING_SEO_RE.match(words[-1]):
        words.pop()
    if words:
        return _tidy(" ".join(words))
    # last resort: first token or the raw string, never empty
    first = raw.split()[0] if raw.split() else raw
    return _tidy(first)[:_TITLE_MAX] or raw[:_TITLE_MAX]


def _is_http(url: Any) -> bool:
    return isinstance(url, str) and url.strip().lower().startswith(
        ("http://", "https://")
    )


def _is_usable_stream(url: Any) -> bool:
    """http(s) and not on the known-dead proxy host denylist (`app.infrastructure.dead_proxy_hosts`)."""
    if not _is_http(url):
        return False
    try:
        from app.infrastructure.dead_proxy_hosts import is_dead_proxy_url
    except ImportError:  # pragma: no cover — bootstrap always adds platform/backend
        return True
    return not is_dead_proxy_url(url)


def pick_stream(streams: Any) -> tuple[Optional[str], Optional[str]]:
    """Pick the best-quality http(s) stream. Returns (url, quality_label) or (None, None) if none usable."""
    if not isinstance(streams, dict):
        return None, None
    valid = {
        str(q): url.strip() for q, url in streams.items() if _is_usable_stream(url)
    }
    if not valid:
        return None, None
    for quality in QUALITY_ORDER:
        if quality in valid:
            return valid[quality], quality

    def _numeric(quality: str) -> int:
        m = re.match(r"(\d+)", quality)
        return int(m.group(1)) if m else -1

    quality, url = max(valid.items(), key=lambda kv: (_numeric(kv[0]), kv[0]))
    return url, quality


def all_streams(streams: Any) -> dict[str, str]:
    """All usable http(s) qualities as {quality_label: url} (ADR-013 Faza 1b quality selector). Empty if none."""
    if not isinstance(streams, dict):
        return {}
    return {str(q): url.strip() for q, url in streams.items() if _is_usable_stream(url)}


def clean_poster(poster: Any) -> Optional[str]:
    """Capture the crawl `poster` as a public display image URL. None when empty/non-http (display metadata only,
    NOT a stream source — safe on the public read DTO, like `thumbnail_file_id`). Truncated to the column width."""
    if not _is_http(poster):
        return None
    return poster.strip()[:_POSTER_URL_MAX]


def content_type_for(categories: Any) -> str:
    """serial → series, multfilm → cartoon, else → movie (ADR-013 transform rule)."""
    cats = set(_as_list(categories))
    if "serial" in cats:
        return "series"
    if "multfilmlar_multiklar" in cats:
        return "cartoon"
    return "movie"


def primary_genre(categories: Any) -> Optional[str]:
    """First film (non-`NON_FILM`) category, mapped to a short display label; None if only non-film cats."""
    for cat in _as_list(categories):
        if cat not in NON_FILM_CATEGORIES:
            return GENRE_LABELS.get(cat, cat)
    return None


def resolve_genre(record: dict[str, Any]) -> Optional[str]:
    """Prefer detail-mapped Uzbek taxonomy → genres list → category label."""
    genre_uz = record.get("genre_uz")
    if isinstance(genre_uz, str) and genre_uz.strip() in _TAXONOMY_GENRES:
        return genre_uz.strip()
    for g in _as_list(record.get("genres")):
        # already Uzbek taxonomy?
        if g in _TAXONOMY_GENRES:
            return g
    return primary_genre(record.get("categories"))


def resolve_language(categories: Any) -> str:
    cats = set(_as_list(categories))
    if "movies-in-english" in cats:
        return "english"
    if "zarfilm" in cats or "rusfilm" in cats:
        return "russian"
    return "uzbek"


def rating_from_votes(likes: Any, dislikes: Any) -> Optional[float]:
    """Map AsilMedia +/- votes to a 0–10 display rating. None if no votes."""
    try:
        up = int(likes) if likes is not None else 0
        down = int(dislikes) if dislikes is not None else 0
    except (TypeError, ValueError):
        return None
    total = up + down
    if total <= 0:
        return None
    return round(min(10.0, max(0.0, 10.0 * up / total)), 1)


def parse_duration_seconds(record: dict[str, Any]) -> Optional[int]:
    raw = record.get("duration_seconds")
    try:
        value = int(raw) if raw is not None else 0
    except (TypeError, ValueError):
        value = 0
    return value if value > 0 else None


def is_non_film_only(categories: Any) -> bool:
    """True when the record has categories and every one of them is non-film → not watchable, skip."""
    cats = _as_list(categories)
    return bool(cats) and all(c in NON_FILM_CATEGORIES for c in cats)


def parse_year(year: Any) -> Optional[int]:
    """int(year) if it falls in the [1888, 2100] catalog range (matches MediaContentCreate), else None."""
    try:
        value = int(year)
    except (TypeError, ValueError):
        return None
    return value if 1888 <= value <= 2100 else None


def build_description(
    synopsis: Any, raw_title: str, record: Optional[dict[str, Any]] = None
) -> Optional[str]:
    """Synopsis + optional credits + RAW title. None if everything empty."""
    parts: list[str] = []
    text = (synopsis or "").strip() if isinstance(synopsis, str) else ""
    if text:
        parts.append(text)
    rec = record or {}
    if rec.get("director"):
        parts.append(f"Rejissyor: {rec['director']}")
    actors = _as_list(rec.get("actors"))
    if actors:
        parts.append("Aktyorlar: " + ", ".join(actors[:12]))
    if rec.get("duration_text"):
        parts.append(f"Davomiyligi: {rec['duration_text']}")
    if rec.get("episode_badge"):
        parts.append(f"Holat: {rec['episode_badge']}")
    genres = _as_list(rec.get("genres"))
    if genres:
        parts.append("Janr: " + ", ".join(genres[:8]))
    raw = (raw_title or "").strip()
    if raw:
        parts.append(f"Asl nom: {raw}")
    return "\n\n".join(parts) or None


def _as_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v) for v in value]
    return []


_DURATION_STOP = re.compile(
    r"\b(?:Aktyorlar|Акт[её]ры|Rejissyor|Режисс[её]р|Janr|Жанр|Yil|Год|Davlat|Страна|Holat|Tarjima)\b",
    re.I,
)


def _clean_duration_text(raw: str) -> Optional[str]:
    """Normalize crawl bleed: '87 min Aktyorlar …' → '87 min'."""
    head = _DURATION_STOP.split(raw, maxsplit=1)[0]
    mm = re.search(r"(\d{1,3})\s*(?:min|мин|дақиқа|daq)\b", head, re.I)
    dm = re.search(r"(\d+)\s*(?:soat|час|h)\b", head, re.I)
    if dm and mm:
        return f"{dm.group(1)} soat {mm.group(1)} min"
    if mm:
        return f"{mm.group(1)} min"
    if dm:
        return f"{dm.group(1)} soat"
    bare = re.search(r"\b(\d{2,3})\b", head)
    if bare:
        return f"{bare.group(1)} min"
    cleaned = re.sub(r"\s+", " ", head).strip()
    if cleaned and re.search(r"\d", cleaned):
        return cleaned[:40]
    return None


@dataclass(frozen=True)
class Skip:
    """A record that is intentionally not ingested."""

    reason: str  # "no_stream" | "non_film"


@dataclass(frozen=True)
class ContentDraft:
    """A transformed draft for one AsilMedia title. `stream_url` may be None for trailers (browse-only)."""

    content_type: str
    numeric_id: int
    custom_code: str
    title: str
    raw_title: str
    stream_url: Optional[str]
    quality: Optional[str]
    stream_variants: dict[str, str] = field(default_factory=dict)
    description: Optional[str] = None
    release_year: Optional[int] = None
    genre: Optional[str] = None
    poster_url: Optional[str] = None
    language: str = "uzbek"
    rating: Optional[float] = None
    duration_seconds: Optional[int] = None
    properties: Optional[dict[str, Any]] = None
    country: Optional[str] = None
    is_published: bool = True
    is_trailer: bool = False


def build_properties(record: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Pack every useful crawl field into MediaContent.properties (max depth)."""
    props: dict[str, Any] = {}
    if record.get("director"):
        props["director"] = str(record["director"])[:200]
    actors = _as_list(record.get("actors"))
    if actors:
        props["actors"] = actors[:40]
    genres = _as_list(record.get("genres"))
    if genres:
        props["genres_ru"] = genres[:16]
    shots = record.get("screenshots")
    if isinstance(shots, list) and shots:
        props["screenshots"] = [str(s)[:1024] for s in shots[:12] if _is_http(s)]
    if record.get("likes") is not None:
        try:
            props["likes"] = int(record["likes"])
        except (TypeError, ValueError):
            pass
    if record.get("dislikes") is not None:
        try:
            props["dislikes"] = int(record["dislikes"])
        except (TypeError, ValueError):
            pass
    if record.get("duration_text"):
        cleaned = _clean_duration_text(str(record["duration_text"]))
        if cleaned:
            props["duration_text"] = cleaned
    if record.get("episode_badge"):
        props["episode_badge"] = str(record["episode_badge"])[:80]
    if record.get("published_at"):
        props["published_at"] = str(record["published_at"])[:64]
    if record.get("url") and _is_http(record.get("url")):
        props["source_url"] = str(record["url"])[:2048]
    cats = _as_list(record.get("categories"))
    if cats:
        props["categories"] = cats
    if record.get("genre_uz"):
        props["genre_uz"] = str(record["genre_uz"])[:100]
    if record.get("country"):
        props["country"] = str(record["country"])[:100]
    return props or None


def transform_record(record: dict[str, Any]) -> Union[ContentDraft, Skip]:
    """Pure transform of one crawl record into a ContentDraft or a Skip. Raises ValueError on a malformed id."""
    categories = record.get("categories")
    if is_non_film_only(categories):
        return Skip("non_film")

    cats = set(_as_list(categories))
    is_trailer = "premyera" in cats

    stream_url, quality = pick_stream(record.get("streams"))
    if stream_url is None or quality is None:
        if not is_trailer:
            return Skip("no_stream")
        stream_url, quality = None, None

    raw_id = record.get("id")
    if raw_id is None:
        raise ValueError("record has no id")
    numeric_id = int(raw_id)
    if numeric_id < 1:
        raise ValueError(f"numeric_id must be >= 1, got {numeric_id}")

    raw_title = str(record.get("title") or "")
    release_year = parse_year(record.get("year"))
    title = clean_title(raw_title, release_year) or f"AsilMedia {numeric_id}"

    genre = resolve_genre(record)
    if is_trailer:
        genre = "Treyler"
    elif genre not in _TAXONOMY_GENRES:
        if "movies-in-english" in cats or "zarfilm" in cats or "rusfilm" in cats:
            genre = "Xorij"

    return ContentDraft(
        content_type=content_type_for(categories),
        numeric_id=numeric_id,
        custom_code=format_bridge_id(numeric_id),
        title=title[:_TITLE_MAX],
        raw_title=raw_title,
        stream_url=(stream_url[:_STREAM_URL_MAX] if stream_url else None),
        quality=quality,
        stream_variants={
            q: u[:_STREAM_URL_MAX]
            for q, u in all_streams(record.get("streams")).items()
        },
        description=build_description(record.get("synopsis"), raw_title, record),
        release_year=release_year,
        genre=genre,
        poster_url=clean_poster(record.get("poster")),
        language=resolve_language(categories),
        rating=rating_from_votes(record.get("likes"), record.get("dislikes")),
        duration_seconds=parse_duration_seconds(record),
        properties=build_properties(record),
        country=(str(record["country"])[:100] if record.get("country") else None),
        is_trailer=is_trailer,
    )


# ---------------------------------------------------------------------------------------------------------
# DB write layer (session-injected; imports the core/platform layers lazily so the pure transform above has
# no DB/app import dependency — the unit tests import this module without a database)
# ---------------------------------------------------------------------------------------------------------


async def _upsert_proxy_title(platform_session: Any, draft: ContentDraft) -> None:
    """Upsert the platform `PublicTitle` (proxy source) by `tezkino_id == draft.custom_code`. Caller commits."""
    from sqlalchemy import select

    from app.infrastructure.models import PublicTitle

    result = await platform_session.execute(
        select(PublicTitle).where(PublicTitle.tezkino_id == draft.custom_code)
    )
    row = result.scalar_one_or_none()
    if row is None:
        row = PublicTitle(tezkino_id=draft.custom_code)
        platform_session.add(row)
    row.source_type = "proxy"
    row.stream_url = draft.stream_url
    row.stream_variants = (
        json.dumps(draft.stream_variants, ensure_ascii=False)
        if draft.stream_variants
        else None
    )
    if draft.title:
        row.title = draft.title[:_PUBLIC_TITLE_MAX]
    if draft.duration_seconds:
        row.duration = draft.duration_seconds


def _draft_fields(draft: ContentDraft) -> dict[str, Any]:
    """Validate + normalize the draft into a core write-fields dict (via the core DTO)."""
    from core.schemas.content import MediaContentCreate

    create = MediaContentCreate(
        content_type=draft.content_type,
        numeric_id=draft.numeric_id,
        title=draft.title,
        custom_code=draft.custom_code,
        description=draft.description,
        release_year=draft.release_year,
        genre=draft.genre,
        poster_url=draft.poster_url,
        language=draft.language,
        rating=draft.rating,
        is_published=draft.is_published,
        properties=draft.properties,
        country=draft.country,
    )
    return create.model_dump()


async def write_draft(
    core_session: Any, platform_session: Any, draft: ContentDraft
) -> str:
    """Write one draft into both stores. Returns 'created' or 'updated'. Idempotent (pre-check by numeric_id).

    Core and platform are two independent stores (ADR-004/006) → each is committed separately.
    Trailers without a stream create/update core only (browseable, not watchable).
    """
    from core.db.models.enums import MediaContentType
    from core.db.queries.admin_queries import create_content, update_content
    from core.db.queries.media_queries import get_media_content_by_numeric_id

    fields = _draft_fields(draft)
    ct_enum = MediaContentType(draft.content_type)

    existing = await get_media_content_by_numeric_id(
        core_session, draft.numeric_id, include_unpublished=True
    )
    if existing is None:
        await create_content(core_session, ct_enum, fields)
        action = "created"
    else:
        # Preserve curated taxonomy genres (genres.json / enrich_genres) over coarse category labels.
        existing_genre = getattr(existing, "genre", None)
        draft_genre = fields.get("genre")
        if (
            existing_genre
            and existing_genre in _TAXONOMY_GENRES
            and (not draft_genre or draft_genre not in _TAXONOMY_GENRES)
            and draft_genre != "Treyler"
        ):
            fields["genre"] = existing_genre
        # Merge properties rather than wipe on partial re-ingest
        if draft.properties and getattr(existing, "properties", None):
            merged = dict(existing.properties or {})
            merged.update(draft.properties)
            fields["properties"] = merged
        await update_content(core_session, existing.id, fields)
        action = "updated"
    await core_session.commit()

    if draft.stream_url:
        await _upsert_proxy_title(platform_session, draft)
        await platform_session.commit()
    return action


# ---------------------------------------------------------------------------------------------------------
# Orchestration + reporting
# ---------------------------------------------------------------------------------------------------------


@dataclass
class Summary:
    total: int = 0
    created: int = 0
    updated: int = 0
    would_ingest: int = 0
    skipped_no_stream: int = 0
    skipped_non_film: int = 0
    errors: int = 0
    samples: list[dict[str, Any]] = field(default_factory=list)
    error_samples: list[tuple[Any, str]] = field(default_factory=list)

    @property
    def ingested(self) -> int:
        return self.created + self.updated


async def run_ingest(
    records: list[dict[str, Any]],
    core_session: Any = None,
    platform_session: Any = None,
    *,
    limit: Optional[int] = None,
    dry_run: bool = False,
    sample_cap: int = 25,
) -> Summary:
    """Transform + (optionally) write records. Stops after `limit` VALID records. Session-injected."""
    summary = Summary()
    valid_seen = 0
    for record in records:
        summary.total += 1
        try:
            result = transform_record(record)
        except Exception as exc:  # noqa: BLE001 — malformed record is a data-quality error, keep going
            summary.errors += 1
            if len(summary.error_samples) < sample_cap:
                summary.error_samples.append((record.get("id"), str(exc)))
            continue

        if isinstance(result, Skip):
            if result.reason == "no_stream":
                summary.skipped_no_stream += 1
            elif result.reason == "non_film":
                summary.skipped_non_film += 1
            else:
                summary.errors += 1
            continue

        if limit is not None and valid_seen >= limit:
            break
        valid_seen += 1

        action = "would_ingest"
        if not dry_run:
            try:
                action = await write_draft(core_session, platform_session, result)
                if action == "created":
                    summary.created += 1
                else:
                    summary.updated += 1
            except Exception as exc:  # noqa: BLE001 — one bad row must not abort the batch
                summary.errors += 1
                if len(summary.error_samples) < sample_cap:
                    summary.error_samples.append((result.numeric_id, str(exc)))
                continue
        else:
            summary.would_ingest += 1

        if len(summary.samples) < sample_cap:
            summary.samples.append(
                {
                    "numeric_id": result.numeric_id,
                    "custom_code": result.custom_code,
                    "content_type": result.content_type,
                    "title": result.title,
                    "raw_title": result.raw_title,
                    "quality": result.quality,
                    "stream_url": result.stream_url,
                    "action": action,
                }
            )
    return summary


def load_catalog(path: Path) -> list[dict[str, Any]]:
    """Read catalog.json (object keyed by id, or an array) → list of records."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        return [v for v in data.values() if isinstance(v, dict)]
    if isinstance(data, list):
        return [v for v in data if isinstance(v, dict)]
    raise ValueError(f"Unexpected catalog shape in {path}: {type(data).__name__}")


def _make_async_engine(db_url: str):
    """Convert a sync-style DB URL to its async driver and build an engine (mirrors app.infrastructure.database)."""
    from sqlalchemy.engine import make_url
    from sqlalchemy.ext.asyncio import create_async_engine

    url = make_url(db_url)
    if url.drivername == "postgresql":
        url = url.set(drivername="postgresql+asyncpg")
        if "schema" in url.query:
            query = dict(url.query)
            del query["schema"]
            url = url.set(query=query)
    elif url.drivername == "sqlite":
        url = url.set(drivername="sqlite+aiosqlite")
    return create_async_engine(url, pool_pre_ping=True)


async def _run_with_dbs(
    records: list[dict[str, Any]],
    core_url: str,
    platform_url: str,
    limit: Optional[int],
) -> Summary:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    core_engine = _make_async_engine(core_url)
    platform_engine = _make_async_engine(platform_url)
    core_sm = async_sessionmaker(
        core_engine, class_=AsyncSession, expire_on_commit=False
    )
    platform_sm = async_sessionmaker(
        platform_engine, class_=AsyncSession, expire_on_commit=False
    )
    try:
        async with core_sm() as core_session, platform_sm() as platform_session:
            return await run_ingest(
                records, core_session, platform_session, limit=limit, dry_run=False
            )
    finally:
        await core_engine.dispose()
        await platform_engine.dispose()


def _print_summary(summary: Summary, *, dry_run: bool) -> None:
    print("AsilMedia ingest summary" + (" (DRY RUN — no DB writes)" if dry_run else ""))
    print(f"  records scanned      : {summary.total}")
    if dry_run:
        print(f"  would ingest         : {summary.would_ingest}")
    else:
        print(f"  created              : {summary.created}")
        print(f"  updated              : {summary.updated}")
        print(f"  ingested (total)     : {summary.ingested}")
    print(f"  skipped (no stream)  : {summary.skipped_no_stream}")
    print(f"  skipped (non-film)   : {summary.skipped_non_film}")
    print(f"  errors               : {summary.errors}")
    if summary.samples:
        print("\n  sample transformed titles:")
        for s in summary.samples:
            print(
                f"    [{s['content_type']:<7}] {s['custom_code']:<9} "
                f"{s['quality']:<6} {s['title']}"
            )
            print(f"                raw : {s['raw_title'][:88]}")
    if summary.error_samples:
        print("\n  errors (sample):")
        for rid, msg in summary.error_samples[:10]:
            print(f"    id={rid}: {msg}")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--catalog",
        type=Path,
        default=DEFAULT_CATALOG,
        help="catalog.json path (READ-ONLY).",
    )
    parser.add_argument(
        "--limit", type=int, default=None, help="Ingest only the first N valid records."
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Transform + report only; no DB writes."
    )
    parser.add_argument(
        "--db-url",
        default=None,
        help="Platform DB URL (default: app settings database_url).",
    )
    parser.add_argument(
        "--core-db-url",
        default=None,
        help="Core DB URL (default: app settings core_database_url).",
    )
    args = parser.parse_args(argv)

    if not args.catalog.is_file():
        print(f"Catalog not found: {args.catalog}", file=sys.stderr)
        return 1
    if args.limit is not None and args.limit < 1:
        print("--limit must be >= 1", file=sys.stderr)
        return 2

    records = load_catalog(args.catalog)

    if args.dry_run:
        summary = asyncio.run(run_ingest(records, limit=args.limit, dry_run=True))
    else:
        from app.config import get_settings

        settings = get_settings()
        core_url = args.core_db_url or settings.core_database_url
        platform_url = args.db_url or settings.database_url
        summary = asyncio.run(
            _run_with_dbs(records, core_url, platform_url, args.limit)
        )

    _print_summary(summary, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
