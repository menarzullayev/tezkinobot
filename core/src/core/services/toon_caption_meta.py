"""Build storage caption metadata from catalog API + core DB."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any

from core.constants.bridge_id import format_bridge_id
from core.services.toon_caption import ToonCaption, format_storage_caption, format_toon_block


def _repo_root() -> Path:
    """Repository root: the nearest ancestor that holds platform/backend.

    Checkout: core/src/core/services -> climbs to the repo root. Docker image: /app/core/services has no
    platform/backend, so it falls back to the old parents[2] (/app), which is what the image used before the
    src-layout move. parents[N] is never used directly: shallow layouts have fewer than N+1 parents.
    """
    here = Path(__file__).resolve()
    for ancestor in here.parents:
        if (ancestor / "platform" / "backend").is_dir():
            return ancestor
    return here.parents[2] if len(here.parents) > 2 else here.parent


_REPO = _repo_root()
DEFAULT_CORE_DB = _REPO / "platform/backend/data/core.db"

_PLATFORM_CODE_KEYS = {
    "direct": "code",
    "instagram": "code_ig",
    "tiktok": "code_tt",
    "youtube": "code_yt",
    "telegram": "code_tg",
    "facebook": "code_fb",
}


def _normalize_lang(raw: str | None) -> str:
    if not raw:
        return "uz"
    low = raw.lower()
    if low in ("uz", "uzbek", "o'zbekcha"):
        return "uz"
    if low in ("ru", "russian", "ruscha"):
        return "ru"
    return low


def _film_props(film: dict[str, Any]) -> dict[str, Any]:
    props = film.get("properties")
    return props if isinstance(props, dict) else {}


def _short_pub(iso: str | None) -> str | None:
    if not iso:
        return None
    return iso[:10] if len(iso) >= 10 else iso


def _format_cast(actors: Any, *, max_names: int = 3) -> str | None:
    if not isinstance(actors, list) or not actors:
        return None
    names = [str(a).strip() for a in actors if str(a).strip()][:max_names]
    if not names:
        return None
    text = ", ".join(names)
    if len(actors) > max_names:
        text += ", …"
    return text


def _parse_rating(film: dict[str, Any]) -> float | None:
    raw = film.get("rating")
    if raw is None:
        return None
    try:
        return float(raw)
    except TypeError, ValueError:
        return None


def load_platform_codes(core_db: Path, content_id: int) -> dict[str, str]:
    """Return code, code_ig, … for a catalog content_id."""
    out: dict[str, str] = {}
    if not core_db.is_file():
        return out
    con = sqlite3.connect(core_db)
    try:
        rows = con.execute(
            "SELECT platform, code FROM content_codes WHERE content_id = ? AND is_custom = 0",
            (content_id,),
        ).fetchall()
    finally:
        con.close()
    for platform, code in rows:
        key = _PLATFORM_CODE_KEYS.get(platform)
        if key:
            out[key] = str(code)
    return out


def build_caption_meta(
    film: dict[str, Any],
    *,
    quality: str,
    file_size: int,
    duration_sec: int,
    core_db: Path = DEFAULT_CORE_DB,
    ts: int | None = None,
    msg_id: int | None = None,
) -> ToonCaption:
    """Assemble ToonCaption v:2 from catalog detail + file stats."""
    cid = int(film["id"])
    props = _film_props(film)
    codes = load_platform_codes(core_db, cid)
    direct = codes.get("code") or film.get("direct_code") or str(film.get("numeric_id"))

    likes = props.get("likes")
    dislikes = props.get("dislikes")
    try:
        likes_i = int(likes) if likes is not None else None
    except TypeError, ValueError:
        likes_i = None
    try:
        dislikes_i = int(dislikes) if dislikes is not None else None
    except TypeError, ValueError:
        dislikes_i = None

    country = film.get("country") or props.get("country")
    duration_text = props.get("duration_text")
    if not duration_text and duration_sec > 0:
        mins = max(1, round(duration_sec / 60))
        duration_text = f"{mins} min"

    return ToonCaption(
        tid=str(film["custom_code"] or format_bridge_id(film["numeric_id"])),
        nid=int(film["numeric_id"]),
        cid=cid,
        q=quality,
        code=str(direct),
        code_ig=codes.get("code_ig"),
        code_tt=codes.get("code_tt"),
        code_yt=codes.get("code_yt"),
        code_tg=codes.get("code_tg"),
        code_fb=codes.get("code_fb"),
        title=str(film.get("title") or ""),
        ct=str(film.get("content_type") or "movie"),
        y=int(film.get("release_year") or 0),
        genre=str(film.get("genre") or ""),
        lang=_normalize_lang(film.get("language")),
        dur=int(duration_sec),
        size=int(file_size),
        v=2,
        ts=ts if ts is not None else int(time.time()),
        dir=str(props["director"]).strip() if props.get("director") else None,
        rating=_parse_rating(film),
        pub=_short_pub(props.get("published_at")),
        src="asilmedia",
        likes=likes_i,
        dislikes=dislikes_i,
        country=str(country).strip() if country else None,
        msg_id=msg_id,
        duration_text=str(duration_text).strip() if duration_text else None,
        cast=_format_cast(props.get("actors")),
    )


def build_storage_caption(
    film: dict[str, Any],
    *,
    quality: str,
    file_size: int,
    duration_sec: int,
    core_db: Path = DEFAULT_CORE_DB,
    msg_id: int | None = None,
) -> str:
    meta = build_caption_meta(
        film,
        quality=quality,
        file_size=file_size,
        duration_sec=duration_sec,
        core_db=core_db,
        msg_id=msg_id,
    )
    return format_storage_caption(meta)


def meta_to_toon_block(meta: ToonCaption) -> str:
    return format_toon_block(
        tid=meta.tid,
        nid=meta.nid,
        cid=meta.cid,
        q=meta.q,
        code=meta.code,
        title=meta.title,
        ct=meta.ct,
        y=meta.y,
        genre=meta.genre,
        lang=meta.lang,
        dur=meta.dur,
        size=meta.size,
        v=meta.v,
        ts=meta.ts,
        code_ig=meta.code_ig,
        code_tt=meta.code_tt,
        code_yt=meta.code_yt,
        code_tg=meta.code_tg,
        code_fb=meta.code_fb,
        season=meta.season,
        ep=meta.ep,
        ep_title=meta.ep_title,
        dir=meta.dir,
        rating=meta.rating,
        pub=meta.pub,
        src=meta.src,
        likes=meta.likes,
        dislikes=meta.dislikes,
        country=meta.country,
        msg_id=meta.msg_id,
    )
