"""AsilMedia ingest transformer tests — ADR-013 Faza 1b.

Two layers, matching the script's design:
  * PURE transform unit tests (no DB) — title cleaning, content_type mapping, quality selection, skips,
    id/custom_code derivation, year bounds.
  * A small INTEGRATION test — ingest 3 crafted records into in-memory core + platform stores, assert the
    MediaContent (published) + PublicTitle(proxy) rows, that the ADR-012 A1 bridge resolves them as watchable,
    and that a re-run is idempotent (no duplicates).

The script lives at repo-root `scripts/`; the platform conftest puts the repo root on sys.path so
`scripts.ingest_asilmedia` imports here. Route/query coroutines are driven directly (platform test style).
"""

import asyncio

from core.constants.bridge_id import BRIDGE_ID_PREFIX
from scripts.ingest_asilmedia import (
    ContentDraft,
    Skip,
    build_description,
    clean_poster,
    clean_title,
    content_type_for,
    is_non_film_only,
    parse_year,
    pick_stream,
    primary_genre,
    run_ingest,
    transform_record,
)
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

# ----------------------------------------------------------------------------- crafted records


def _movie_record():
    return {
        "id": "9001",
        "title": "Superqiz 2026 Premyera Super ayol Supermen Uzbek tilida O'zbekcha tarjima kino Full HD tas-ix",
        "categories": ["tarjima_kinolar", "xorijfilm", "dasturlar", "o-yinlar"],
        "streams": {
            "480p": "https://cdn.example/superqiz-480.mp4",
            "720p": "https://cdn.example/superqiz-720.mp4",
            "1080p": "https://cdn.example/superqiz-1080.mp4",
        },
        "synopsis": "Kosmik sarguzasht.",
        "year": 2026,
        "poster": "https://asilmedia.org/uploads/mini/shortstory/31/superqiz.webp",
    }


def _series_record():
    return {
        "id": "9002",
        "title": "Qora ro'yxat 2024 Uzbek tilida barcha qismlar",
        "categories": ["serial", "tarjima_kinolar"],
        "streams": {"720p": "https://cdn.example/qora-720.mp4"},
        "synopsis": "",
        "year": 2024,
        "poster": "",  # empty poster → poster_url stays None
    }


def _cartoon_record():
    return {
        "id": "9003",
        "title": "Minionlar 2015 Multfilm Uzbek tilida tarjima",
        "categories": ["multfilmlar_multiklar", "tarjima_kinolar"],
        "streams": {"480p": "https://cdn.example/minion-480.mp4"},
        "synopsis": "Sariq qahramonlar.",
        "year": 2015,
    }


# ----------------------------------------------------------------------------- PURE transform unit tests


def test_clean_title_strips_seo_noise_keeps_leading_name():
    assert clean_title(_movie_record()["title"], 2026) == "Superqiz"
    # cut at the first SEO token when it precedes the year ("Premyera")
    assert clean_title("Men Frankeldaman Premyera 2025 Uzbek tilida O'zbekcha tarjima", 2025) == "Men Frankeldaman"
    # alias separator → keep the primary name
    assert clean_title("Koloniya / Zombi virusi 2026 Uzbek tilida", 2026) == "Koloniya"
    # a clean title with no noise survives intact
    assert clean_title("Obsessiya", None) == "Obsessiya"


def test_clean_title_fallback_when_leading_is_noise():
    # title that opens with a year → nothing before the cut → fall back to first words (SEO-trimmed)
    out = clean_title("2026 Premyera Ramziy nom", 2026)
    assert out and out.lower() != "premyera"


def test_build_description_keeps_raw_title_and_synopsis():
    raw = _movie_record()["title"]
    desc = build_description("Kosmik sarguzasht.", raw)
    assert desc is not None
    assert "Kosmik sarguzasht." in desc
    assert raw in desc  # nothing lost — raw title retained verbatim
    # synopsis-less record still keeps the raw title
    only_raw = build_description("", raw)
    assert only_raw is not None and raw in only_raw
    assert build_description("", "") is None


def test_content_type_mapping():
    assert content_type_for(["serial", "tarjima_kinolar"]) == "series"
    assert content_type_for(["multfilmlar_multiklar", "tarjima_kinolar"]) == "cartoon"
    assert content_type_for(["tarjima_kinolar", "xorijfilm"]) == "movie"
    # serial wins over multfilm when both present (checked first)
    assert content_type_for(["serial", "multfilmlar_multiklar"]) == "series"
    assert content_type_for([]) == "movie"


def test_pick_stream_prefers_highest_quality():
    url, q = pick_stream(_movie_record()["streams"])
    assert q == "1080p"
    assert url == "https://cdn.example/superqiz-1080.mp4"
    # 480p over nothing
    assert pick_stream({"480p": "https://x/a.mp4"}) == ("https://x/a.mp4", "480p")
    # a LISTED preference (480p) wins over an unlisted higher one (2160p) — spec order is 1080>720>480>360, else any
    assert pick_stream({"2160p": "https://x/4k.mp4", "480p": "https://x/sd.mp4"})[1] == "480p"
    # only unlisted labels → "else any" picks the highest numeric-prefixed http url deterministically
    assert pick_stream({"2160p": "https://x/4k.mp4", "src1": "https://x/s.mp4"})[1] == "2160p"
    assert pick_stream({"src1": "https://x/only.mp4"}) == ("https://x/only.mp4", "src1")


def test_pick_stream_skips_non_http_and_empty():
    assert pick_stream({}) == (None, None)
    assert pick_stream({"480p": "ftp://x/a.mp4"}) == (None, None)
    assert pick_stream({"480p": ""}) == (None, None)
    assert pick_stream(None) == (None, None)


def test_non_film_only_detection():
    assert is_non_film_only(["dasturlar", "o-yinlar", "onlayn-tv"]) is True
    assert is_non_film_only(["tarjima_kinolar", "dasturlar"]) is False
    assert is_non_film_only([]) is False


def test_primary_genre_first_film_category():
    assert primary_genre(["tarjima_kinolar", "xorijfilm"]) == "Tarjima"
    assert primary_genre(["dasturlar", "serial"]) == "Serial"  # skips the non-film category
    assert primary_genre(["dasturlar", "o-yinlar"]) is None


def test_clean_poster_keeps_http_skips_empty_and_non_http():
    assert clean_poster("https://asilmedia.org/uploads/mini/p.webp") == "https://asilmedia.org/uploads/mini/p.webp"
    assert clean_poster("http://asilmedia.org/p.jpg") == "http://asilmedia.org/p.jpg"
    assert clean_poster("  https://x/p.webp  ") == "https://x/p.webp"  # trimmed
    # empty / missing / non-http → None (leave poster_url unset)
    assert clean_poster("") is None
    assert clean_poster(None) is None
    assert clean_poster("/uploads/mini/relative.webp") is None
    assert clean_poster("ftp://x/p.webp") is None
    # over-long URL is truncated to the column width (1024)
    long_url = "https://x/" + "a" * 2000 + ".webp"
    out = clean_poster(long_url)
    assert out is not None and len(out) == 1024


def test_parse_year_bounds():
    assert parse_year(2026) == 2026
    assert parse_year("1999") == 1999
    assert parse_year(1700) is None  # below 1888
    assert parse_year(3000) is None  # above 2100
    assert parse_year(None) is None
    assert parse_year("abc") is None


def test_transform_record_movie_full():
    draft = transform_record(_movie_record())
    assert isinstance(draft, ContentDraft)
    assert draft.content_type == "movie"
    assert draft.numeric_id == 9001
    assert draft.custom_code == "as-9001"  # A1 bridge id convention
    assert draft.title == "Superqiz"
    assert draft.quality == "1080p"
    assert draft.stream_url == "https://cdn.example/superqiz-1080.mp4"
    assert draft.release_year == 2026
    assert draft.genre == "Tarjima"
    assert draft.language == "uzbek"
    assert draft.is_published is True
    assert draft.description is not None and _movie_record()["title"] in draft.description
    # poster captured from the record's `poster` http URL
    assert draft.poster_url == "https://asilmedia.org/uploads/mini/shortstory/31/superqiz.webp"


def test_transform_record_empty_poster_is_none():
    # series record carries an empty poster string → poster_url stays None
    draft = transform_record(_series_record())
    assert isinstance(draft, ContentDraft)
    assert draft.poster_url is None
    # a record with no poster key at all is also None
    no_poster = dict(_series_record())
    del no_poster["poster"]
    record = transform_record(no_poster)
    assert not isinstance(record, Skip)
    assert record.poster_url is None


def test_transform_record_skips():
    # no usable stream
    no_stream = {"id": "1", "title": "X", "categories": ["tarjima_kinolar"], "streams": {}}
    assert transform_record(no_stream) == Skip("no_stream")
    # only non-film categories (even if it has a stream)
    non_film = {
        "id": "2",
        "title": "TV",
        "categories": ["onlayn-tv", "dasturlar"],
        "streams": {"480p": "https://x/a.mp4"},
    }
    assert transform_record(non_film) == Skip("non_film")


def test_transform_record_out_of_range_year_becomes_none():
    rec = _cartoon_record()
    rec["year"] = 1700
    draft = transform_record(rec)
    assert isinstance(draft, ContentDraft)
    assert draft.release_year is None


def test_transform_record_malformed_id_raises():
    import pytest

    with pytest.raises(ValueError):
        transform_record(
            {
                "id": "not-a-number",
                "title": "X",
                "categories": ["tarjima_kinolar"],
                "streams": {"480p": "https://x/a.mp4"},
            }
        )


def test_run_ingest_dry_run_counts_without_db():
    records = [
        _movie_record(),
        _series_record(),
        _cartoon_record(),
        {"id": "5", "title": "no stream", "categories": ["tarjima_kinolar"], "streams": {}},
    ]
    summary = asyncio.run(run_ingest(records, dry_run=True))
    assert summary.total == 4
    assert summary.would_ingest == 3
    assert summary.skipped_no_stream == 1
    assert summary.ingested == 0  # dry run never writes


def test_run_ingest_limit_stops_after_n_valid():
    records = [_movie_record(), _series_record(), _cartoon_record()]
    summary = asyncio.run(run_ingest(records, limit=2, dry_run=True))
    assert summary.would_ingest == 2


# ----------------------------------------------------------------------------- INTEGRATION (both stores)


async def _new_engine(base):
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(base.metadata.create_all)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _integration_flow():
    from core.db.models import Base as CoreBase
    from core.db.models.media import MediaContent

    from app.infrastructure.database import Base as PlatformBase
    from app.infrastructure.models import PublicTitle
    from app.modules.access_entitlement.infrastructure.public_titles import get_watchable_public_title

    core_engine, core_sm = await _new_engine(CoreBase)
    plat_engine, plat_sm = await _new_engine(PlatformBase)

    records = [_movie_record(), _series_record(), _cartoon_record()]
    try:
        async with core_sm() as core_db, plat_sm() as plat_db:
            summary = await run_ingest(records, core_db, plat_db, dry_run=False)
            assert summary.created == 3
            assert summary.updated == 0
            assert summary.ingested == 3

        # --- core: 3 published MediaContent with the right polymorphic types
        async with core_sm() as core_db:
            total = (await core_db.execute(select(func.count(MediaContent.id)))).scalar_one()
            assert total == 3
            rows = (await core_db.execute(select(MediaContent).order_by(MediaContent.numeric_id))).scalars().all()
            by_code = {r.custom_code: r for r in rows}
            assert set(by_code) == {"as-9001", "as-9002", "as-9003"}
            assert all(r.is_published for r in rows)
            assert by_code["as-9001"].content_type.value == "movie"
            assert by_code["as-9002"].content_type.value == "series"
            assert by_code["as-9003"].content_type.value == "cartoon"
            assert by_code["as-9001"].title == "Superqiz"
            # poster_url written from the record's `poster` (http) — empty poster stays None
            assert by_code["as-9001"].poster_url == "https://asilmedia.org/uploads/mini/shortstory/31/superqiz.webp"
            assert by_code["as-9002"].poster_url is None

        # --- platform: 3 proxy PublicTitles, tezkino_id == custom_code, stream_url set
        async with plat_sm() as plat_db:
            titles = (await plat_db.execute(select(PublicTitle))).scalars().all()
            assert len(titles) == 3
            for t in titles:
                assert t.source_type == "proxy"
                assert t.stream_url and t.stream_url.startswith("https://")
                assert t.tezkino_id.startswith(BRIDGE_ID_PREFIX)
            # A1 bridge: each film resolves as watchable via its custom_code
            for code in ("as-9001", "as-9002", "as-9003"):
                watchable = await get_watchable_public_title(plat_db, code)
                assert watchable is not None, code
                assert watchable.source_type == "proxy"
            # movie picked the 1080p source
            movie_title = next(t for t in titles if t.tezkino_id == "as-9001")
            assert movie_title.stream_url == "https://cdn.example/superqiz-1080.mp4"

        # --- idempotent re-run: no new rows, all counted as updates
        async with core_sm() as core_db, plat_sm() as plat_db:
            summary2 = await run_ingest(records, core_db, plat_db, dry_run=False)
            assert summary2.created == 0
            assert summary2.updated == 3
        async with core_sm() as core_db:
            assert (await core_db.execute(select(func.count(MediaContent.id)))).scalar_one() == 3
        async with plat_sm() as plat_db:
            assert (await plat_db.execute(select(func.count(PublicTitle.id)))).scalar_one() == 3
    finally:
        await core_engine.dispose()
        await plat_engine.dispose()


def test_ingest_integration_both_stores_and_bridge():
    asyncio.run(_integration_flow())
