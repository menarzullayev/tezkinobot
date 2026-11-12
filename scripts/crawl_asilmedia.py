#!/usr/bin/env python3
"""
AsilMedia unique catalog crawler (listing + detail streams + incremental sync).

Outputs:
  data/asilmedia/catalog.json   — unique films by news id
  data/asilmedia/progress.json  — resume / sync state
  data/asilmedia/summary.json   — counts / timing
  data/asilmedia/catalog_array.json — flat export (newest first)

Usage:
  python3 scripts/crawl_asilmedia.py                 # full listing + streams (resume)
  python3 scripts/crawl_asilmedia.py --listing-only
  python3 scripts/crawl_asilmedia.py --streams-only
  python3 scripts/crawl_asilmedia.py --incremental   # RSS + top pages → new/changed only
  python3 scripts/crawl_asilmedia.py --incremental --pages 5 --limit-streams 200
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Optional

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "asilmedia"
CATALOG_PATH = DATA / "catalog.json"
PROGRESS_PATH = DATA / "progress.json"
SUMMARY_PATH = DATA / "summary.json"

UA = "Mozilla/5.0 (compatible; TezkinoCatalog/1.0; +https://tezkino.bugvector.uz)"
BASE = "https://asilmedia.org"
RSS_URL = f"{BASE}/rss.xml"

CATEGORIES = [
    "tarjima_kinolar",
    "xorijfilm",
    "rusfilm",
    "serial",
    "multfilmlar_multiklar",
    "premyera",  # site nav label: Treylerlar (Tez kunda)
    "dasturlar",
    "o-yinlar",
    "onlayn-tv",
    "zarfilm",
    "movies-in-english",
]

ID_RE = re.compile(r"/(\d+)-[^\"'\s>]+\.html")
GUID_ID_RE = re.compile(r"/(\d+)-")
SLEEP_LISTING = (0.30, 0.55)
SLEEP_DETAIL = (0.40, 0.85)
MAX_RETRIES = 4
QUALITY_ORDER = ["1080p", "720p", "480p", "360p", "240p"]

# Russian genre tokens → cinema taxonomy (enrich_genres.TAXONOMY / cinema sidebar)
_RU_GENRE_MAP = {
    "приключения": "Sarguzasht",
    "боевик": "Jangari",
    "фэнтези": "Fentezi",
    "фантастика": "Fantastika",
    "триллер": "Triller",
    "драма": "Drama",
    "ужасы": "Qo'rqinchli",
    "комедия": "Komediya",
    "мелодрама": "Melodrama",
    "детектив": "Detektiv",
    "криминал": "Detektiv",
    "мультфильм": "Multfilm",
    "семейный": "Oilaviy",
    "исторический": "Tarixiy",
    "документальный": "Hujjatli",
    "спорт": "Sport",
    "музыкальный": "Musiqiy",
    "музыка": "Musiqiy",
    "научная фантастика": "Ilmiy-fantastika",
    "биография": "Hujjatli",
    "военный": "Jangari",
    "вестерн": "Sarguzasht",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# Release-year recovery from the SEO title.
#
# The old fallback searched `"<title> <url>"` for the FIRST 4-digit number, so a number in the
# film's own name ("2067: Davr tuynugi" -> 2067, Blade Runner "2049" -> 2049) or the asilmedia
# post id in the URL (/2094-tron-elfov.html -> 2094) became the release year. It also only ran
# when the country parse failed, which coupled two unrelated fields.
#
# AsilMedia titles are keyword strings that put the release year after the film's name, next to
# a language marker: "<name> 2020 Uzbek tilida O'zbekcha tarjima kino HD". So prefer a year that
# sits against one of those markers; otherwise take the LAST plausible year in the title, since a
# number belonging to the name ("2067: Davr tuynugi", "G'alati narsalar: 1985-yil") comes first.
# The URL is never read.
#
# Measured over the 13,597-row catalog: this recovers all 9 impossible years (2067 -> 2020,
# 2040 -> 2019, 2050 -> 2008), corrects 102 more, and fills 395 rows that had none.
_YEAR_CANDIDATE = re.compile(r"\b((?:19|20)\d{2})\b")
_YEAR_ANCHORS = (
    re.compile(r"uzbek\s+tilida\s+((?:19|20)\d{2})\b", re.I),
    re.compile(r"\b((?:19|20)\d{2})\s+(?:uzbek\s+tilida|o'?zbekcha)", re.I),
)


def _plausible_year(year: int | None) -> int | None:
    """Reject anything outside [1888, next year] — a film cannot premiere in 2094."""
    if year is None:
        return None
    return year if 1888 <= year <= datetime.now(timezone.utc).year + 1 else None


def _year_from_title(title: str) -> int | None:
    """Best-effort release year from the title. Only a fallback — `meta["year"]` wins."""
    for pattern in _YEAR_ANCHORS:
        m = pattern.search(title)
        if m:
            year = _plausible_year(int(m.group(1)))
            if year:
                return year
    candidates = [
        y
        for y in (_plausible_year(int(v)) for v in _YEAR_CANDIDATE.findall(title))
        if y
    ]
    return candidates[-1] if candidates else None


def load_json(path: Path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Unique tmp avoids races when two writers share *.json.tmp
    tmp = path.with_suffix(f"{path.suffix}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def fetch(url: str) -> str:
    last_err = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": UA,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "uz,ru;q=0.8,en;q=0.6",
                },
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                return resp.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            last_err = e
            time.sleep(min(4.0, 0.5 * attempt + random.random()))
    raise RuntimeError(f"fetch failed {url}: {last_err}")


def sleep_range(bounds: tuple[float, float]) -> None:
    time.sleep(random.uniform(*bounds))


def last_page_for(html: str, slug: str) -> int:
    pages = [int(x) for x in re.findall(rf"/films/{re.escape(slug)}/page/(\d+)/", html)]
    return max(pages) if pages else 1


def abs_url(href: str) -> str:
    if not href:
        return ""
    if href.startswith("http"):
        return href
    if href.startswith("//"):
        return "https:" + href
    if not href.startswith("/"):
        href = "/" + href
    return BASE + href


def _card_root(a):
    """Nearest article/card ancestor for a listing link (bs4 has no reliable Tag.closest here)."""
    for parent in a.parents:
        name = getattr(parent, "name", None)
        if name == "article":
            return parent
        classes = parent.get("class") if hasattr(parent, "get") else None
        if classes and "card" in classes:
            return parent
    return a


def parse_listing_cards(html: str, category: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    items: list[dict] = []
    for a in soup.select("a.card__link[href]"):
        href = a.get("href") or ""
        m = ID_RE.search(href)
        if not m:
            continue
        title_el = a.select_one(".card__title, h2, h3")
        title = (title_el.get_text(" ", strip=True) if title_el else "") or (
            a.get("title") or ""
        ).strip()
        img = a.select_one("img")
        poster = ""
        if img:
            poster = img.get("src") or img.get("data-src") or ""
            if poster:
                poster = abs_url(poster)
        card = _card_root(a)
        qualities = [
            b.get_text(strip=True)
            for b in card.select(".badge--hd, .badge--quality, .card__badges .badge")
            if b.get_text(strip=True)
        ]
        rating_el = card.select_one(".card__rating, .badge--rating")
        rating_text = rating_el.get_text(" ", strip=True) if rating_el else ""
        episode_el = card.select_one(".card__episode, .card__status, .badge--episode")
        episode_badge = episode_el.get_text(" ", strip=True) if episode_el else ""
        items.append(
            {
                "id": m.group(1),
                "title": title,
                "url": abs_url(href.split("#")[0]),
                "poster": poster,
                "category": category,
                "listing_qualities": qualities,
                "listing_rating": rating_text,
                "episode_badge": episode_badge,
            }
        )
    if not items:
        seen = set()
        for a in soup.select("a[href]"):
            href = a.get("href") or ""
            m = ID_RE.search(href)
            if not m or m.group(1) in seen:
                continue
            if "/films/" in href and ".html" not in href:
                continue
            seen.add(m.group(1))
            items.append(
                {
                    "id": m.group(1),
                    "title": a.get_text(" ", strip=True)[:200],
                    "url": abs_url(href.split("#")[0]),
                    "poster": "",
                    "category": category,
                }
            )
    return items


def empty_row(nid: str) -> dict[str, Any]:
    return {
        "id": nid,
        "title": "",
        "url": "",
        "poster": "",
        "categories": [],
        "streams": {},
        "qualities": [],
        "source": "asilmedia",
        "enriched": False,
        "enriched_at": None,
        "error": None,
        "genres": [],
        "genre_uz": None,
        "director": None,
        "actors": [],
        "duration_text": None,
        "duration_seconds": None,
        "likes": None,
        "dislikes": None,
        "screenshots": [],
        "episode_badge": None,
        "published_at": None,
        "synopsis": None,
        "year": None,
        "country": None,
    }


def merge_item(catalog: dict, item: dict) -> bool:
    """Merge listing/RSS item into catalog. Returns True if this is a new id."""
    nid = str(item["id"])
    is_new = nid not in catalog
    if is_new:
        catalog[nid] = empty_row(nid)
    row = catalog[nid]
    cat = item.get("category")
    if cat and cat not in row["categories"]:
        row["categories"].append(cat)
    if item.get("title") and (
        not row["title"] or len(item["title"]) > len(row["title"])
    ):
        row["title"] = item["title"]
    if item.get("poster") and not row.get("poster"):
        row["poster"] = item["poster"]
    if item.get("url") and not row.get("url"):
        row["url"] = item["url"]
    if item.get("episode_badge"):
        row["episode_badge"] = item["episode_badge"]
    if item.get("synopsis") and not row.get("synopsis"):
        row["synopsis"] = item["synopsis"]
    if item.get("published_at"):
        row["published_at"] = item["published_at"]
    return is_new


def crawl_listings(
    catalog: dict,
    progress: dict,
    *,
    force_pages: Optional[int] = None,
    categories: Optional[list[str]] = None,
) -> int:
    """Crawl category listings. If force_pages is set, always re-fetch pages 1..N (incremental).

    Returns count of newly discovered ids.
    """
    done_pages = set(progress.get("listing_done") or [])
    new_count = 0
    slugs = categories or CATEGORIES
    for slug in slugs:
        list_url = f"{BASE}/films/{slug}/"
        print(f"\n== listing {slug}", flush=True)
        try:
            html1 = fetch(list_url)
        except Exception as e:  # noqa: BLE001
            print(f"   ERROR fetch {slug}: {e}", flush=True)
            continue
        sleep_range(SLEEP_LISTING)
        lp = last_page_for(html1, slug)
        print(f"   pages: {lp}", flush=True)
        page_limit = lp if force_pages is None else min(lp, force_pages)

        for page in range(1, page_limit + 1):
            key = f"{slug}:{page}"
            if force_pages is None and key in done_pages:
                continue
            url = list_url if page == 1 else f"{BASE}/films/{slug}/page/{page}/"
            try:
                html = html1 if page == 1 else fetch(url)
                if page > 1:
                    sleep_range(SLEEP_LISTING)
                cards = parse_listing_cards(html, slug)
                for c in cards:
                    if merge_item(catalog, c):
                        new_count += 1
                if force_pages is None:
                    done_pages.add(key)
                    progress["listing_done"] = sorted(done_pages)
                progress["updated_at"] = utc_now()
                if page == 1 or page % 10 == 0 or page == page_limit:
                    save_json(CATALOG_PATH, catalog)
                    save_json(PROGRESS_PATH, progress)
                    print(
                        f"   {slug} p{page}/{page_limit} cards={len(cards)} "
                        f"unique={len(catalog)} new={new_count}",
                        flush=True,
                    )
            except Exception as e:  # noqa: BLE001
                print(f"   ERROR {key}: {e}", flush=True)
                progress.setdefault("listing_errors", []).append(
                    {"key": key, "error": str(e), "at": utc_now()}
                )
                save_json(PROGRESS_PATH, progress)
                sleep_range((1.5, 3.0))

    if force_pages is None:
        progress["listing_complete"] = True
    progress["updated_at"] = utc_now()
    save_json(CATALOG_PATH, catalog)
    save_json(PROGRESS_PATH, progress)
    print(f"\nListing done. unique={len(catalog)} new={new_count}", flush=True)
    return new_count


def _normalize_quality(name: str, url: str, existing: dict[str, str]) -> str:
    m = re.search(r"(\d{3,4})\s*[pP]", name) or re.search(r"(\d{3,4})\s*[pP]", url)
    base = (m.group(1) + "p") if m else ""
    server_m = re.search(r"(\d+)\s*-?\s*server", name, re.I)
    server_n = server_m.group(1) if server_m else ""
    if base:
        key = base if not server_n or server_n == "1" else f"{base}-{server_n}"
    else:
        key = f"src{len(existing) + 1}"
    # avoid overwrite collisions
    if key in existing and existing[key] != url:
        n = 2
        while f"{key}-{n}" in existing:
            n += 1
        key = f"{key}-{n}"
    return key


def parse_detail_streams(html: str) -> dict[str, str]:
    soup = BeautifulSoup(html, "lxml")
    streams: dict[str, str] = {}

    for btn in soup.select("button.fs-player__tab[data-url], [data-url][data-name]"):
        url = (btn.get("data-url") or "").strip()
        name = (btn.get("data-name") or btn.get_text(" ", strip=True) or "").strip()
        if not url or not url.startswith("http"):
            continue
        q = _normalize_quality(name, url, streams)
        streams[q] = url

    for a in soup.select("a[href]"):
        href = a.get("href") or ""
        if "fayllar" not in href and not href.endswith(".mp4"):
            continue
        if not href.startswith("http"):
            continue
        text = a.get_text(" ", strip=True)
        q = _normalize_quality(text, href, streams)
        streams.setdefault(q, href)

    ordered: dict[str, str] = {}
    for q in QUALITY_ORDER:
        if q in streams:
            ordered[q] = streams[q]
    for q, u in streams.items():
        if q not in ordered:
            ordered[q] = u
    return ordered


def _parse_meta_block(soup: BeautifulSoup) -> dict[str, Any]:
    """Extract Janr / Rejissyor / Aktyorlar / Yil / Davomiyligi from detail page."""
    out: dict[str, Any] = {
        "genres": [],
        "director": None,
        "actors": [],
        "year": None,
        "country": None,
        "duration_text": None,
        "duration_seconds": None,
    }
    # Prefer a contiguous text blob that contains the labels
    blob = ""
    for el in soup.select(
        ".fs-info, .finfo, .full-info, .pmovie__info, .page__text, .full-story"
    ):
        t = el.get_text(" ", strip=True)
        if "Janr" in t or "Rejissyor" in t or "Aktyorlar" in t:
            blob = t
            break
    if not blob:
        # fallback: whole page text (bounded)
        blob = soup.get_text(" ", strip=True)[:4000]

    def _slice(label: str, stop_labels: tuple[str, ...]) -> str:
        # Stop at the next label even when the page omits ":" after it (common on AsilMedia).
        m = re.search(
            rf"{label}\s*:\s*(.+?)(?=(?:{'|'.join(stop_labels)})\b|$)", blob, re.I
        )
        return m.group(1).strip(" ,;") if m else ""

    stops = (
        "Janr",
        "Rejissyor",
        "Aktyorlar",
        "Yil",
        "Davomiyligi",
        "Davlat",
        "Tarjima",
    )
    janr = _slice("Janr", stops)
    if janr:
        out["genres"] = [g.strip() for g in re.split(r"[,/]", janr) if g.strip()][:12]
    director = _slice("Rejissyor", stops)
    if director:
        out["director"] = director[:200]
    actors = _slice("Aktyorlar", stops)
    if actors:
        out["actors"] = [a.strip() for a in actors.split(",") if a.strip()][:30]
    year_s = _slice("Yil", stops)
    # Only the "Yil:" slice — falling back to `blob` took the first 4-digit number anywhere on
    # the page, which is a release year only by luck.
    ym = re.search(r"(?:19|20)\d{2}", year_s)
    if ym:
        out["year"] = _plausible_year(int(ym.group(0)))
    country = _slice("Davlat", stops)
    if country:
        out["country"] = country[:100]
    dur = _slice("Davomiyligi", stops)
    if dur:
        dm = re.search(r"(\d+)\s*(?:soat|час|h)", dur, re.I)
        mm = re.search(r"(\d+)\s*(?:min|мин|дақиқа|daq)", dur, re.I)
        seconds = 0
        if dm:
            seconds += int(dm.group(1)) * 3600
        if mm:
            seconds += int(mm.group(1)) * 60
        if not seconds:
            only_m = re.search(r"(\d{2,3})", dur)
            if only_m:
                seconds = int(only_m.group(1)) * 60
        out["duration_seconds"] = seconds or None
        if dm and mm:
            out["duration_text"] = f"{dm.group(1)} soat {mm.group(1)} min"
        elif mm:
            out["duration_text"] = f"{mm.group(1)} min"
        elif dm:
            out["duration_text"] = f"{dm.group(1)} soat"
        elif seconds:
            out["duration_text"] = f"{seconds // 60} min"
        else:
            out["duration_text"] = dur[:40]
    return out


def map_genre_uz(genres_ru: list[str]) -> Optional[str]:
    for g in genres_ru:
        key = g.strip().lower()
        if key in _RU_GENRE_MAP:
            return _RU_GENRE_MAP[key]
        # substring match
        for ru, uz in _RU_GENRE_MAP.items():
            if ru in key:
                return uz
    return None


def clean_title(raw: str) -> str:
    t = re.sub(r"\s+", " ", raw or "").strip()
    if len(t) > 120:
        m = re.split(r"\s+Uzbek tilida|\s+O'zbekcha|\s+Premyera|\s+/", t, maxsplit=1)
        if m and len(m[0]) >= 3:
            t = m[0].strip(" /|-")
    return t


def enrich_one(row: dict[str, Any]) -> None:
    url = row.get("url")
    if not url:
        row["error"] = "no_url"
        return
    html = fetch(url)
    sleep_range(SLEEP_DETAIL)
    streams = parse_detail_streams(html)
    soup = BeautifulSoup(html, "lxml")
    h1 = soup.select_one("h1")
    if h1:
        row["title"] = clean_title(h1.get_text(" ", strip=True)) or row["title"]
    og = soup.select_one('meta[property="og:image"]')
    if og and og.get("content"):
        row["poster"] = abs_url(og["content"])
    desc = soup.select_one(".full-text, .fs-text, [itemprop='description']")
    if desc:
        row["synopsis"] = desc.get_text(" ", strip=True)[:1200]
    else:
        md = soup.select_one('meta[name="description"]')
        if md and md.get("content") and not row.get("synopsis"):
            row["synopsis"] = md["content"].strip()[:1200]

    meta = _parse_meta_block(soup)
    if meta["genres"]:
        row["genres"] = meta["genres"]
        row["genre_uz"] = map_genre_uz(meta["genres"])
    if meta["director"]:
        row["director"] = meta["director"]
    if meta["actors"]:
        row["actors"] = meta["actors"]
    if meta["duration_text"]:
        row["duration_text"] = meta["duration_text"]
        row["duration_seconds"] = meta["duration_seconds"]
    if meta["year"]:
        row["year"] = meta["year"]
    if meta.get("country"):
        row["country"] = meta["country"]
    if not row.get("year"):
        row["year"] = _year_from_title(row.get("title") or "")

    likes_el = soup.select_one(".frate-likes, [class*=likes]")
    dis_el = soup.select_one(".frate-dislikes, [class*=dislikes]")
    if likes_el:
        lm = re.search(r"\d+", likes_el.get_text())
        if lm:
            row["likes"] = int(lm.group(0))
    if dis_el:
        dm = re.search(r"\d+", dis_el.get_text())
        if dm:
            row["dislikes"] = int(dm.group(0))

    shots = []
    for img in soup.select(
        "img.fs-screenshot, .fs-screenshots img, [class*=screenshot] img, img[class*=screenshot]"
    ):
        src = abs_url(img.get("src") or img.get("data-src") or "")
        if src and src not in shots:
            shots.append(src)
        if len(shots) >= 8:
            break
    if shots:
        row["screenshots"] = shots

    # episode badge from detail if present
    ep = soup.select_one(".card__episode, .fs-episode, [class*=episode]")
    if ep and ep.get_text(strip=True):
        row["episode_badge"] = ep.get_text(" ", strip=True)[:80]

    row["streams"] = streams
    row["qualities"] = list(streams.keys())
    row["enriched"] = True
    row["enriched_at"] = utc_now()
    row["error"] = None if streams else "no_streams_found"


def enrich_streams(
    catalog: dict,
    progress: dict,
    *,
    limit: int | None = None,
    only_ids: Optional[set[str]] = None,
    force: bool = False,
) -> int:
    """Enrich detail pages. Returns number of rows processed."""
    done = set(progress.get("streams_done") or [])
    if only_ids is not None:
        pending = [i for i in sorted(only_ids, key=lambda x: int(x)) if i in catalog]
    else:
        ids = sorted(catalog.keys(), key=lambda x: int(x))
        if force:
            pending = ids
        else:
            pending = [
                i for i in ids if i not in done and not catalog[i].get("enriched")
            ]

    if limit is not None:
        pending = pending[:limit]

    total = len(pending)
    print(f"\n== enrich streams pending={total}", flush=True)
    processed = 0

    for n, nid in enumerate(pending, 1):
        row = catalog[nid]
        try:
            enrich_one(row)
        except Exception as e:  # noqa: BLE001
            row["error"] = str(e)[:300]
            print(f"   ERROR {nid}: {e}", flush=True)
            sleep_range((1.5, 3.0))

        done.add(nid)
        progress["streams_done"] = sorted(done)
        progress["updated_at"] = utc_now()
        processed += 1

        if n % 50 == 0 or n == total:
            save_json(CATALOG_PATH, catalog)
            save_json(PROGRESS_PATH, progress)
            with_streams = sum(1 for v in catalog.values() if v.get("streams"))
            print(
                f"   enrich {n}/{total} id={nid} streams={len(row.get('streams') or {})} "
                f"with_streams={with_streams} unique={len(catalog)}",
                flush=True,
            )

    progress["streams_complete"] = len(done) >= len(catalog)
    progress["updated_at"] = utc_now()
    save_json(CATALOG_PATH, catalog)
    save_json(PROGRESS_PATH, progress)
    return processed


def parse_rss(xml_text: str) -> list[dict]:
    """Parse AsilMedia RSS (DLE short+full duplicated items). Dedupes by news id."""
    # DLE wraps items in custom tags; extract <item>...</item> blocks
    items_raw = re.findall(r"<item\b[^>]*>.*?</item>", xml_text, flags=re.I | re.S)
    seen: set[str] = set()
    out: list[dict] = []
    for block in items_raw:
        try:
            # simpler regex extract
            title_m = re.search(r"<title>(.*?)</title>", block, re.I | re.S)
            link_m = re.search(r"<link>(.*?)</link>", block, re.I | re.S)
            guid_m = re.search(r"<guid[^>]*>(.*?)</guid>", block, re.I | re.S)
            cat_m = re.search(r"<category>(.*?)</category>", block, re.I | re.S)
            date_m = re.search(r"<pubDate>(.*?)</pubDate>", block, re.I | re.S)
            desc_m = re.search(r"<description>(.*?)</description>", block, re.I | re.S)
            turbo_m = re.search(
                r"<turbo:content[^>]*><!\[CDATA\[(.*?)\]\]></turbo:content>",
                block,
                re.I | re.S,
            )
            link = (
                link_m.group(1) if link_m else guid_m.group(1) if guid_m else ""
            ).strip()
            link = re.sub(r"<!\[CDATA\[|\]\]>", "", link).strip()
            id_m = GUID_ID_RE.search(link) or GUID_ID_RE.search(block)
            if not id_m:
                continue
            nid = id_m.group(1)
            if nid in seen:
                continue
            seen.add(nid)
            title = re.sub(
                r"<!\[CDATA\[|\]\]>", "", title_m.group(1) if title_m else ""
            ).strip()
            title = BeautifulSoup(title, "lxml").get_text(" ", strip=True)
            cat_raw = BeautifulSoup(
                re.sub(r"<!\[CDATA\[|\]\]>", "", cat_m.group(1) if cat_m else ""),
                "lxml",
            ).get_text(" ", strip=True)
            category = _map_rss_category(cat_raw)
            synopsis = ""
            if turbo_m:
                synopsis = BeautifulSoup(turbo_m.group(1), "lxml").get_text(
                    " ", strip=True
                )[:1200]
            elif desc_m:
                synopsis = BeautifulSoup(
                    re.sub(r"<!\[CDATA\[|\]\]>", "", desc_m.group(1)), "lxml"
                ).get_text(" ", strip=True)[:1200]
            pub = None
            if date_m:
                try:
                    pub = (
                        parsedate_to_datetime(date_m.group(1).strip())
                        .astimezone(timezone.utc)
                        .isoformat()
                    )
                except Exception:  # noqa: BLE001
                    pub = date_m.group(1).strip()
            # poster from description img
            poster = ""
            img_m = re.search(r'<img[^>]+src="([^"]+)"', block, re.I)
            if img_m:
                poster = abs_url(img_m.group(1))
            out.append(
                {
                    "id": nid,
                    "title": title,
                    "url": abs_url(link),
                    "poster": poster,
                    "category": category,
                    "synopsis": synopsis,
                    "published_at": pub,
                }
            )
        except Exception:  # noqa: BLE001
            continue
    return out


def _map_rss_category(raw: str) -> str:
    low = (raw or "").lower()
    if "serial" in low:
        return "serial"
    if "multfilm" in low:
        return "multfilmlar_multiklar"
    if "treyler" in low or "tez kunda" in low:
        return "premyera"
    if "rus" in low:
        return "rusfilm"
    if "xorij" in low or "zarfilm" in low:
        return "zarfilm"
    return "tarjima_kinolar"


def crawl_rss(catalog: dict, progress: dict) -> tuple[int, set[str]]:
    """Fetch RSS and merge. Returns (new_count, touched_ids)."""
    print("\n== RSS feed", flush=True)
    xml = fetch(RSS_URL)
    items = parse_rss(xml)
    print(f"   rss unique items={len(items)}", flush=True)
    new_count = 0
    touched: set[str] = set()
    for it in items:
        is_new = merge_item(catalog, it)
        touched.add(str(it["id"]))
        if is_new:
            new_count += 1
            # new items must be re-enriched
            catalog[str(it["id"])]["enriched"] = False
        else:
            # if pubDate newer than enriched_at → mark for re-enrich (serial episode updates)
            row = catalog[str(it["id"])]
            pub = it.get("published_at")
            enr = row.get("enriched_at")
            if pub and enr and pub > enr:
                row["enriched"] = False
                touched.add(str(it["id"]))
            elif pub and not enr:
                row["enriched"] = False
    progress["rss_last_at"] = utc_now()
    progress["rss_items"] = len(items)
    progress["updated_at"] = utc_now()
    save_json(CATALOG_PATH, catalog)
    save_json(PROGRESS_PATH, progress)
    print(f"   rss new={new_count} touched={len(touched)}", flush=True)
    return new_count, touched


def crawl_incremental(
    catalog: dict,
    progress: dict,
    *,
    pages: int = 3,
    limit_streams: int | None = None,
) -> dict[str, int]:
    """RSS + top category pages + enrich only new/stale rows."""
    stats = {"rss_new": 0, "listing_new": 0, "enriched": 0}
    rss_new, touched = crawl_rss(catalog, progress)
    stats["rss_new"] = rss_new

    listing_new = crawl_listings(catalog, progress, force_pages=pages)
    stats["listing_new"] = listing_new

    # pending = not enriched OR in touched and missing streams
    pending_ids = {
        nid
        for nid, row in catalog.items()
        if (not row.get("enriched")) or (nid in touched and not row.get("streams"))
    }
    # also brand-new from listing
    for nid, row in catalog.items():
        if not row.get("enriched") and not row.get("streams"):
            pending_ids.add(nid)

    print(f"\n== incremental pending enrich={len(pending_ids)}", flush=True)
    stats["enriched"] = enrich_streams(
        catalog, progress, limit=limit_streams, only_ids=pending_ids, force=True
    )
    progress["last_incremental_at"] = utc_now()
    save_json(PROGRESS_PATH, progress)
    return stats


def write_summary(catalog: dict, progress: dict, started: str) -> None:
    with_streams = sum(1 for v in catalog.values() if v.get("streams"))
    by_cat: dict[str, int] = {}
    for v in catalog.values():
        for c in v.get("categories") or []:
            by_cat[c] = by_cat.get(c, 0) + 1
    summary = {
        "started_at": started,
        "finished_at": utc_now(),
        "unique_titles": len(catalog),
        "with_streams": with_streams,
        "without_streams": len(catalog) - with_streams,
        "by_category": dict(sorted(by_cat.items(), key=lambda x: -x[1])),
        "listing_complete": bool(progress.get("listing_complete")),
        "streams_complete": bool(progress.get("streams_complete")),
        "last_incremental_at": progress.get("last_incremental_at"),
        "max_id": max((int(i) for i in catalog), default=0),
        "min_id": min((int(i) for i in catalog), default=0),
    }
    save_json(SUMMARY_PATH, summary)
    export = sorted(catalog.values(), key=lambda r: int(r["id"]), reverse=True)
    save_json(DATA / "catalog_array.json", export)
    print("\n=== SUMMARY ===", flush=True)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--listing-only", action="store_true")
    ap.add_argument("--streams-only", action="store_true")
    ap.add_argument(
        "--incremental", action="store_true", help="RSS + top pages + enrich deltas"
    )
    ap.add_argument(
        "--pages", type=int, default=3, help="Top pages per category in --incremental"
    )
    ap.add_argument("--limit-streams", type=int, default=None)
    ap.add_argument(
        "--categories",
        type=str,
        default="",
        help="Comma-separated category slugs override (full listing mode)",
    )
    args = ap.parse_args()

    DATA.mkdir(parents=True, exist_ok=True)
    started = utc_now()
    catalog = load_json(CATALOG_PATH, {})
    if isinstance(catalog, list):
        catalog = {str(x["id"]): x for x in catalog}
    # ensure string keys
    catalog = {str(k): v for k, v in catalog.items()}
    progress = load_json(PROGRESS_PATH, {"listing_done": [], "streams_done": []})

    print(f"Tezkino AsilMedia crawler start {started}", flush=True)
    print(f"existing unique={len(catalog)}", flush=True)

    cats = [c.strip() for c in args.categories.split(",") if c.strip()] or None

    if args.incremental:
        stats = crawl_incremental(
            catalog, progress, pages=args.pages, limit_streams=args.limit_streams
        )
        print(f"\nIncremental stats: {stats}", flush=True)
    else:
        if not args.streams_only:
            crawl_listings(catalog, progress, categories=cats)
        if not args.listing_only:
            enrich_streams(catalog, progress, limit=args.limit_streams)

    write_summary(catalog, progress, started)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nInterrupted — progress saved.", flush=True)
        raise SystemExit(130)
