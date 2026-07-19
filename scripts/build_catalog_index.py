#!/usr/bin/env python3
"""Build a slim SPA catalog index from data/asilmedia crawl output.

Reads catalog.json (object) or catalog_array.json; writes under public/catalog/:
  meta.json          — counts, categories, chunk map
  index.json         — slim list for home/search (default: with_streams only)
  streams/NNNN.json  — playback detail chunks (streams + short synopsis)

Usage:
  python3 scripts/build_catalog_index.py
  python3 scripts/build_catalog_index.py --include-no-stream
  python3 scripts/build_catalog_index.py --chunk-size 500
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SRC_DIR = ROOT / "data" / "asilmedia"
DEFAULT_OUT_DIR = ROOT / "public" / "catalog"

CATEGORY_LABELS = {
    "tarjima_kinolar": "Tarjima",
    "multfilmlar_multiklar": "Multfilm",
    "serial": "Serial",
    "premyera": "Premyera",
    "rusfilm": "Rus film",
    "xorijfilm": "Xorij",
    "dasturlar": "Dastur",
    "o-yinlar": "O‘yin",
    "onlayn-tv": "TV",
}

SEO_NOISE = re.compile(
    r"""(?ix)
    \s*
    (?:
      uzbek\s+tilida|
      o'?zbek(?:cha)?(?:\s+tilida)?(?:\s+tarjima)?|
      tarjima(?:\s+kino|\s+serial)?|
      full\s*hd|
      tas-?ix|
      skachat|
      download|
      prem[y']?era|
      multfilm(?:lar)?|
      barcha\s+qismlar|
      480p|720p|1080p|
      смотреть(?:\s+онлайн)?|
      онлайн|
      бесплатно|
      в\s+хорошем\s+качестве|
      \(asilmedia\.net\)|
      asilmedia
    )
    \s*
    """,
)

YEAR_RE = re.compile(r"\b((?:19|20)\d{2})\b")

# Trailing "Country + film/kino" and production tags (SEO, not title)
COUNTRY_FILM_TAIL = re.compile(
    r"""(?ix)
    \s*
    (?:
      (?:
        qozoq(?:iston)?|qozog'?iston|aqsh|aq\s*sh|amerika|rossiya|rus|
        yaponiya|koreya|xitoy|fransiya|germaniya|eron|tayvan|malayziya|
        shvetsiya|netflix|marvel|sssr|mosfilm|angliya|turkiya|hind|
        xorij(?:iy)?|o'?zbekiston
      )
      \s+
    )?
    (?:
      filmi?|kino(?:si)?|seriali?|retro\s+filmi?|jangari\s+filmi?|
      komedik\s+filmi?|multfilm(?:lar)?
    )
    \b
    """,
)

SEO_TAIL_WORDS = re.compile(
    r"""(?ix)
    ^(?:
      premyera|uzbek|o'?zbek(?:cha)?|tilida|tarjima|kino|film(?:i)?|
      serial(?:i)?|hd|full|super\s+ayol|supermen|super\s+woman|
      barcha|qismlar|download|skachat|retro|mosfilm|sssr
    )$
    """,
)


def load_catalog(src_dir: Path) -> list[dict]:
    obj_path = src_dir / "catalog.json"
    arr_path = src_dir / "catalog_array.json"
    if obj_path.exists():
        with obj_path.open(encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return list(data.values())
        if isinstance(data, list):
            return data
    if arr_path.exists():
        with arr_path.open(encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            return list(data.values())
    raise FileNotFoundError(f"No catalog.json or catalog_array.json in {src_dir}")


def _is_seo_tail(text: str) -> bool:
    """True if the segment after a year looks like SEO/keyword stuffing."""
    t = (text or "").strip(" -|/.,")
    if not t:
        return True
    if SEO_NOISE.search(t) or COUNTRY_FILM_TAIL.search(t):
        return True
    words = t.split()
    if not words:
        return True
    seo_hits = sum(1 for w in words if SEO_TAIL_WORDS.match(w))
    # Keyword soup after the real title (e.g. "Super ayol Supermen")
    if len(words) <= 6 and seo_hits >= max(1, len(words) // 2):
        return True
    if len(words) >= 2 and seo_hits >= 2:
        return True
    return False


def short_title(title: str) -> str:
    original = (title or "").strip()
    if not original:
        return ""
    t = original
    # Prefer primary name before slash / pipe aliases
    for sep in (" / ", " | ", " · ", " - "):
        if sep in t and len(t.split(sep)[0].strip()) >= 3:
            t = t.split(sep)[0].strip()
            break

    # Cut at year when what follows is empty or SEO noise
    # ("Superqiz 2026 Super ayol Supermen" → "Superqiz")
    ym = YEAR_RE.search(t)
    if ym:
        before = t[: ym.start()].strip(" -|/.,")
        after = t[ym.end() :].strip(" -|/.,")
        if before and _is_seo_tail(after):
            t = before
        elif not before and after:
            t = after
        else:
            t = YEAR_RE.sub(" ", t)

    cleaned = SEO_NOISE.sub(" ", t)
    cleaned = YEAR_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" -|/.,")
    # Soft pass: drop obvious filler words but keep place names that may be the title
    mild = re.sub(
        r"\b(kino(?:si)?|film(?:i)?|hd|uzbek(?:cha)?|serial(?:i)?|retro|premyera|mosfilm|sssr)\b",
        "",
        cleaned,
        flags=re.I,
    )
    mild = re.sub(r"\s{2,}", " ", mild).strip(" -|/.,")

    cleaned = COUNTRY_FILM_TAIL.sub(" ", cleaned)
    cleaned = re.sub(
        r"\b(kino(?:si)?|film(?:i)?|hd|uzbek(?:cha)?|serial(?:i)?|retro|premyera|mosfilm|sssr)\b",
        "",
        cleaned,
        flags=re.I,
    )
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" -|/.,")
    if not cleaned:
        cleaned = mild
    # Drop trailing SEO tokens that survived as single words
    words = cleaned.split()
    while words and SEO_TAIL_WORDS.match(words[-1]):
        words.pop()
    if len(words) > 6:
        words = words[:6]
    cleaned = " ".join(words)
    if cleaned:
        return cleaned
    # Last resort: soft mild, never the raw SEO slug
    words = mild.split()[:6]
    return " ".join(words) if words else original.split()[0][:40]


def has_streams(item: dict) -> bool:
    streams = item.get("streams") or {}
    return bool(isinstance(streams, dict) and any(streams.values()))


def qualities_of(item: dict) -> list[str]:
    q = item.get("qualities")
    if isinstance(q, list) and q:
        return [str(x) for x in q]
    streams = item.get("streams") or {}
    order = ["480p", "720p", "1080p"]
    keys = list(streams.keys()) if isinstance(streams, dict) else []
    return [x for x in order if x in keys] + [x for x in keys if x not in order]


def to_slim(item: dict, *, featured: bool = False) -> dict:
    cats = item.get("categories") or []
    if not isinstance(cats, list):
        cats = []
    cats = [str(c) for c in cats]
    year = item.get("year")
    try:
        year = int(year) if year is not None else None
    except (TypeError, ValueError):
        year = None
    return {
        "id": str(item.get("id")),
        "title": item.get("title") or "",
        "titleShort": short_title(item.get("title") or ""),
        "poster": item.get("poster") or "",
        "categories": cats,
        "qualities": qualities_of(item),
        "year": year,
        "hasStream": has_streams(item),
        "source": item.get("source") or "asilmedia",
        "featured": bool(featured),
    }


def to_detail(item: dict) -> dict:
    synopsis = (item.get("synopsis") or "").strip()
    if len(synopsis) > 360:
        synopsis = synopsis[:357].rstrip() + "…"
    return {
        "streams": item.get("streams") or {},
        "synopsis": synopsis,
        "sourceUrl": item.get("url") or "",
    }


def pick_featured(items: list[dict]) -> str | None:
    """Prefer premyera with streams + poster + synopsis, else newest id."""
    scored: list[tuple[int, int, str]] = []
    for it in items:
        if not has_streams(it):
            continue
        cats = set(it.get("categories") or [])
        score = 0
        if "premyera" in cats:
            score += 100
        if it.get("poster"):
            score += 10
        if it.get("synopsis"):
            score += 5
        try:
            nid = int(str(it.get("id")))
        except ValueError:
            nid = 0
        scored.append((score, nid, str(it.get("id"))))
    if not scored:
        return None
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return scored[0][2]


def write_json(path: Path, obj) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    path.write_text(raw + "\n", encoding="utf-8")
    return len(raw.encode("utf-8"))


def build(
    *,
    src_dir: Path,
    out_dir: Path,
    include_no_stream: bool,
    chunk_size: int,
) -> dict:
    items = load_catalog(src_dir)
    total = len(items)
    with_stream = [it for it in items if has_streams(it)]
    without = total - len(with_stream)

    selected = items if include_no_stream else with_stream

    # Newest first for catalog browsing
    def sort_key(it: dict):
        try:
            return int(str(it.get("id")))
        except ValueError:
            return 0

    selected = sorted(selected, key=sort_key, reverse=True)
    featured_id = pick_featured(selected)

    slim = [to_slim(it, featured=(str(it.get("id")) == featured_id)) for it in selected]

    # Category counts from selected set
    cat_counts: dict[str, int] = {}
    for it in slim:
        for c in it["categories"]:
            cat_counts[c] = cat_counts.get(c, 0) + 1

    # Detail chunks — only items that need playback payloads
    detail_items = [it for it in selected if has_streams(it)]
    detail_items = sorted(detail_items, key=sort_key)  # ascending for stable ranges
    chunks_meta: list[dict] = []
    streams_dir = out_dir / "streams"
    if streams_dir.exists():
        for old in streams_dir.glob("*.json"):
            old.unlink()

    for i in range(0, len(detail_items), chunk_size):
        batch = detail_items[i : i + chunk_size]
        chunk_idx = i // chunk_size
        name = f"{chunk_idx:04d}.json"
        payload = {str(it["id"]): to_detail(it) for it in batch}
        size = write_json(streams_dir / name, payload)
        ids_num = [sort_key(it) for it in batch]
        chunks_meta.append(
            {
                "file": f"streams/{name}",
                "count": len(batch),
                "bytes": size,
                "idMin": min(ids_num) if ids_num else None,
                "idMax": max(ids_num) if ids_num else None,
            }
        )

    # id → chunk index for O(1) client lookup
    id_to_chunk: dict[str, int] = {}
    for i in range(0, len(detail_items), chunk_size):
        ci = i // chunk_size
        for it in detail_items[i : i + chunk_size]:
            id_to_chunk[str(it["id"])] = ci

    index_bytes = write_json(out_dir / "index.json", slim)
    # Compact id→chunk as array of [id, chunk] only when needed; object is fine ~100KB
    chunk_map_bytes = write_json(out_dir / "chunk-map.json", id_to_chunk)

    meta = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "source": str(src_dir.relative_to(ROOT))
        if src_dir.is_relative_to(ROOT)
        else str(src_dir),
        "totalInSource": total,
        "withStreams": len(with_stream),
        "withoutStreams": without,
        "indexCount": len(slim),
        "streamsOnlyDefault": not include_no_stream,
        "featuredId": featured_id,
        "chunkSize": chunk_size,
        "chunks": chunks_meta,
        "categories": [
            {
                "id": cid,
                "label": CATEGORY_LABELS.get(cid, cid),
                "count": cat_counts[cid],
            }
            for cid in sorted(cat_counts, key=lambda c: (-cat_counts[c], c))
        ],
        "files": {
            "index": "index.json",
            "chunkMap": "chunk-map.json",
            "indexBytes": index_bytes,
            "chunkMapBytes": chunk_map_bytes,
        },
    }
    write_json(out_dir / "meta.json", meta)
    return meta


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--src",
        type=Path,
        default=DEFAULT_SRC_DIR,
        help="Directory with catalog.json / catalog_array.json",
    )
    p.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help="Output directory (default: public/catalog)",
    )
    p.add_argument(
        "--include-no-stream",
        action="store_true",
        help="Include titles without playable streams (flagged hasStream:false)",
    )
    p.add_argument(
        "--chunk-size",
        type=int,
        default=500,
        help="Titles per streams/*.json chunk (default: 500)",
    )
    args = p.parse_args(argv)

    if args.chunk_size < 50:
        print("chunk-size must be >= 50", file=sys.stderr)
        return 2

    src_ok = (args.src / "catalog.json").exists() or (
        args.src / "catalog_array.json"
    ).exists()
    existing = args.out / "index.json"
    if not src_ok:
        if existing.exists():
            print(
                f"Source missing ({args.src}); keeping existing {existing}",
                file=sys.stderr,
            )
            return 0
        print(f"No catalog source in {args.src}", file=sys.stderr)
        return 1

    meta = build(
        src_dir=args.src,
        out_dir=args.out,
        include_no_stream=args.include_no_stream,
        chunk_size=args.chunk_size,
    )
    print("Catalog index built:")
    print(f"  out: {args.out}")
    print(f"  index: {meta['indexCount']} items ({meta['files']['indexBytes']} bytes)")
    print(f"  chunks: {len(meta['chunks'])} × ~{args.chunk_size}")
    print(f"  featured: {meta['featuredId']}")
    for ch in meta["chunks"][:3]:
        print(f"    {ch['file']}: {ch['count']} items, {ch['bytes']} bytes")
    if len(meta["chunks"]) > 3:
        print(f"    … +{len(meta['chunks']) - 3} more")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
