#!/usr/bin/env python3
"""
AsilMedia unique catalog crawler (listing + optional detail streams).

Outputs:
  data/asilmedia/catalog.json   — unique films by news id
  data/asilmedia/progress.json  — resume state
  data/asilmedia/summary.json   — counts / timing

Usage:
  python3 scripts/crawl_asilmedia.py              # listing + streams
  python3 scripts/crawl_asilmedia.py --listing-only
  python3 scripts/crawl_asilmedia.py --streams-only
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "asilmedia"
CATALOG_PATH = DATA / "catalog.json"
PROGRESS_PATH = DATA / "progress.json"
SUMMARY_PATH = DATA / "summary.json"

UA = "Mozilla/5.0 (compatible; TezkinoCatalog/1.0; +https://tezkino.bugvector.uz)"
BASE = "https://asilmedia.org"

CATEGORIES = [
    "tarjima_kinolar",
    "xorijfilm",
    "rusfilm",
    "serial",
    "multfilmlar_multiklar",
    "premyera",
    "dasturlar",
    "o-yinlar",
    "onlayn-tv",
]

ID_RE = re.compile(r"/(\d+)-[^\"'\s>]+\.html")
SLEEP_LISTING = (0.35, 0.65)
SLEEP_DETAIL = (0.45, 0.9)
MAX_RETRIES = 4


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_json(path: Path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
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
                    "Accept": "text/html,application/xhtml+xml",
                    "Accept-Language": "uz,ru;q=0.8,en;q=0.6",
                },
            )
            with urllib.request.urlopen(req, timeout=45) as resp:
                return resp.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            last_err = e
            time.sleep(min(8.0, 0.8 * attempt + random.random()))
    raise RuntimeError(f"fetch failed {url}: {last_err}")


def sleep_range(bounds: tuple[float, float]) -> None:
    time.sleep(random.uniform(*bounds))


def last_page_for(html: str, slug: str) -> int:
    pages = [int(x) for x in re.findall(rf"/films/{re.escape(slug)}/page/(\d+)/", html)]
    return max(pages) if pages else 1


def abs_url(href: str) -> str:
    if href.startswith("http"):
        return href
    if href.startswith("//"):
        return "https:" + href
    if not href.startswith("/"):
        href = "/" + href
    return BASE + href


def parse_listing_cards(html: str, category: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    items: list[dict] = []
    for a in soup.select("a.card__link[href]"):
        href = a.get("href") or ""
        m = ID_RE.search(href)
        if not m:
            continue
        news_id = m.group(1)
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
        items.append(
            {
                "id": news_id,
                "title": title,
                "url": abs_url(href.split("#")[0]),
                "poster": poster,
                "category": category,
            }
        )
    # fallback: any film links on page
    if not items:
        seen = set()
        for a in soup.select("a[href]"):
            href = a.get("href") or ""
            m = ID_RE.search(href)
            if not m or m.group(1) in seen:
                continue
            # skip nav / unrelated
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


def merge_item(catalog: dict, item: dict) -> None:
    nid = item["id"]
    if nid not in catalog:
        catalog[nid] = {
            "id": nid,
            "title": item.get("title") or "",
            "url": item.get("url") or "",
            "poster": item.get("poster") or "",
            "categories": [],
            "streams": {},
            "qualities": [],
            "source": "asilmedia",
            "enriched": False,
            "enriched_at": None,
            "error": None,
        }
    row = catalog[nid]
    cat = item.get("category")
    if cat and cat not in row["categories"]:
        row["categories"].append(cat)
    if item.get("title") and (
        not row["title"] or len(item["title"]) > len(row["title"])
    ):
        row["title"] = item["title"]
    if item.get("poster") and not row["poster"]:
        row["poster"] = item["poster"]
    if item.get("url") and not row["url"]:
        row["url"] = item["url"]


def crawl_listings(catalog: dict, progress: dict) -> None:
    done_pages = set(progress.get("listing_done") or [])
    for slug in CATEGORIES:
        list_url = f"{BASE}/films/{slug}/"
        print(f"\n== listing {slug}", flush=True)
        html1 = fetch(list_url)
        sleep_range(SLEEP_LISTING)
        lp = last_page_for(html1, slug)
        print(f"   pages: {lp}", flush=True)

        for page in range(1, lp + 1):
            key = f"{slug}:{page}"
            if key in done_pages:
                continue
            url = list_url if page == 1 else f"{BASE}/films/{slug}/page/{page}/"
            try:
                html = html1 if page == 1 else fetch(url)
                if page > 1:
                    sleep_range(SLEEP_LISTING)
                cards = parse_listing_cards(html, slug)
                for c in cards:
                    merge_item(catalog, c)
                done_pages.add(key)
                progress["listing_done"] = sorted(done_pages)
                progress["updated_at"] = utc_now()
                if page == 1 or page % 10 == 0 or page == lp:
                    save_json(CATALOG_PATH, catalog)
                    save_json(PROGRESS_PATH, progress)
                    print(
                        f"   {slug} p{page}/{lp} cards={len(cards)} unique={len(catalog)}",
                        flush=True,
                    )
            except Exception as e:  # noqa: BLE001
                print(f"   ERROR {key}: {e}", flush=True)
                progress.setdefault("listing_errors", []).append(
                    {"key": key, "error": str(e), "at": utc_now()}
                )
                save_json(PROGRESS_PATH, progress)
                sleep_range((1.5, 3.0))

    progress["listing_complete"] = True
    progress["updated_at"] = utc_now()
    save_json(CATALOG_PATH, catalog)
    save_json(PROGRESS_PATH, progress)
    print(f"\nListing done. unique={len(catalog)}", flush=True)


QUALITY_ORDER = ["480p", "720p", "1080p", "360p", "240p"]


def parse_detail_streams(html: str) -> dict[str, str]:
    soup = BeautifulSoup(html, "lxml")
    streams: dict[str, str] = {}

    for btn in soup.select("button.fs-player__tab[data-url], [data-url][data-name]"):
        url = (btn.get("data-url") or "").strip()
        name = (btn.get("data-name") or btn.get_text(" ", strip=True) or "").strip()
        if not url or not url.startswith("http"):
            continue
        q = name if re.search(r"\d{3,4}p", name, re.I) else ""
        m = re.search(r"(\d{3,4}p)", name, re.I)
        if m:
            q = m.group(1).lower().replace("P", "p")
            q = q if q.endswith("p") else q + "p"
            # normalize 720P -> 720p
            q = re.sub(r"(\d+)p", lambda mm: mm.group(1) + "p", q, flags=re.I)
        if not q:
            m2 = re.search(r"(\d{3,4}p)", url, re.I)
            q = m2.group(1).lower() if m2 else f"src{len(streams) + 1}"
        streams[q] = url

    # download links
    for a in soup.select("a[href]"):
        href = a.get("href") or ""
        if "fayllar" not in href and not href.endswith(".mp4"):
            continue
        if not href.startswith("http"):
            continue
        text = a.get_text(" ", strip=True)
        m = re.search(r"(\d{3,4}p)", text + " " + href, re.I)
        if not m:
            continue
        q = m.group(1).lower()
        streams.setdefault(q, href)

    # ordered clean
    ordered = {}
    for q in QUALITY_ORDER:
        if q in streams:
            ordered[q] = streams[q]
    for q, u in streams.items():
        if q not in ordered:
            ordered[q] = u
    return ordered


def clean_title(raw: str) -> str:
    t = re.sub(r"\s+", " ", raw or "").strip()
    # shorten noisy SEO titles a bit: take before year/uzbek markers if very long
    if len(t) > 120:
        m = re.split(r"\s+Uzbek tilida|\s+O'zbekcha|\s+Premyera|\s+/", t, maxsplit=1)
        if m and len(m[0]) >= 3:
            t = m[0].strip(" /|-")
    return t


def enrich_streams(catalog: dict, progress: dict, limit: int | None = None) -> None:
    ids = sorted(catalog.keys(), key=lambda x: int(x))
    done = set(progress.get("streams_done") or [])
    pending = [i for i in ids if i not in done and not catalog[i].get("enriched")]
    if limit is not None:
        pending = pending[:limit]

    total = len(pending)
    print(f"\n== enrich streams pending={total} (already done={len(done)})", flush=True)

    for n, nid in enumerate(pending, 1):
        row = catalog[nid]
        url = row.get("url")
        if not url:
            done.add(nid)
            continue
        try:
            html = fetch(url)
            sleep_range(SLEEP_DETAIL)
            streams = parse_detail_streams(html)
            soup = BeautifulSoup(html, "lxml")
            h1 = soup.select_one("h1")
            if h1:
                row["title"] = clean_title(h1.get_text(" ", strip=True)) or row["title"]
            og = soup.select_one('meta[property="og:image"]')
            if og and og.get("content"):
                row["poster"] = og["content"]
            # synopsis
            desc = soup.select_one(".full-text, .fs-text, [itemprop='description']")
            if desc:
                row["synopsis"] = desc.get_text(" ", strip=True)[:800]
            year_m = re.search(r"\b(19|20)\d{2}\b", row.get("title", "") + " " + url)
            if year_m:
                row["year"] = int(year_m.group(0))

            row["streams"] = streams
            row["qualities"] = list(streams.keys())
            row["enriched"] = True
            row["enriched_at"] = utc_now()
            row["error"] = None if streams else "no_streams_found"
        except Exception as e:  # noqa: BLE001
            row["error"] = str(e)[:300]
            print(f"   ERROR {nid}: {e}", flush=True)
            sleep_range((1.5, 3.0))

        done.add(nid)
        progress["streams_done"] = sorted(done)
        progress["updated_at"] = utc_now()

        if n % 25 == 0 or n == total:
            save_json(CATALOG_PATH, catalog)
            save_json(PROGRESS_PATH, progress)
            with_streams = sum(1 for v in catalog.values() if v.get("streams"))
            print(
                f"   enrich {n}/{total} id={nid} streams={len(row.get('streams') or {})} "
                f"with_streams={with_streams} unique={len(catalog)}",
                flush=True,
            )

    progress["streams_complete"] = len(done) >= len(ids)
    progress["updated_at"] = utc_now()
    save_json(CATALOG_PATH, catalog)
    save_json(PROGRESS_PATH, progress)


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
        "max_id": max((int(i) for i in catalog), default=0),
        "min_id": min((int(i) for i in catalog), default=0),
    }
    save_json(SUMMARY_PATH, summary)
    # also flat array export for app import
    export = sorted(catalog.values(), key=lambda r: int(r["id"]), reverse=True)
    save_json(DATA / "catalog_array.json", export)
    print("\n=== SUMMARY ===", flush=True)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--listing-only", action="store_true")
    ap.add_argument("--streams-only", action="store_true")
    ap.add_argument("--limit-streams", type=int, default=None)
    args = ap.parse_args()

    DATA.mkdir(parents=True, exist_ok=True)
    started = utc_now()
    catalog = load_json(CATALOG_PATH, {})
    # normalize if stored as list
    if isinstance(catalog, list):
        catalog = {str(x["id"]): x for x in catalog}
    progress = load_json(PROGRESS_PATH, {"listing_done": [], "streams_done": []})

    print(f"Tezkino AsilMedia crawler start {started}", flush=True)
    print(f"existing unique={len(catalog)}", flush=True)

    if not args.streams_only:
        crawl_listings(catalog, progress)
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
