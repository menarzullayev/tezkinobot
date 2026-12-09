"""TOON caption parser — v:1/v:2 rich storage format."""

from pathlib import Path
from typing import Any

import pytest

from core.services.toon_caption import (
    ToonCaption,
    ToonParseError,
    format_storage_caption,
    format_token,
    format_toon_block,
    parse_toon_caption,
    try_parse_toon_caption,
)
from core.services.toon_caption_meta import build_caption_meta


def _sample_meta(**overrides: Any) -> ToonCaption:
    base: dict[str, Any] = {
        "film": {
            "id": 10761,
            "numeric_id": 18427,
            "custom_code": "as-18427",
            "direct_code": "59381",
            "title": "O'rgimchak odam: Yangi kun",
            "content_type": "movie",
            "release_year": 2026,
            "genre": "Fantastika",
            "language": "uzbek",
            "rating": 9.3,
            "properties": {
                "director": "Destin Daniel Cretton",
                "actors": ["Tom Holland", "Zendaya", "Sydney Sweeney"],
                "duration_text": "150 min",
                "published_at": "2026-08-02T19:07:59+00:00",
                "likes": 780,
                "dislikes": 55,
            },
        },
        "quality": "720p",
        "file_size": 1224484406,
        "duration_sec": 8641,
        "ts": 1724500800,
    }
    # Hermetic: no platform core.db lookup (the default path is the local dev file, which varies by machine).
    base.setdefault("core_db", Path("no-platform-core.db"))
    base.update(overrides)
    return build_caption_meta(**base)


def test_quoted_title_token() -> None:
    assert (
        format_token("title", "O'rgimchak odam: Yangi kun") == 'title:"O\'rgimchak odam: Yangi kun"'
    )


def test_v1_block_roundtrip() -> None:
    meta = _sample_meta()
    block = format_toon_block(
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
        v=1,
        ts=meta.ts,
        code_ig="10779",
        code_tt="21078",
    )
    assert 'title:"O\'rgimchak odam: Yangi kun"' in block
    assert "code_ig:10779" in block
    parsed = parse_toon_caption(block)
    assert parsed.title == meta.title
    assert parsed.code_ig == "10779"
    assert parsed.v == 1


def test_parse_from_html_storage_caption() -> None:
    meta = _sample_meta()
    full = format_storage_caption(meta)
    assert "<b>" in full
    assert "<pre>" in full
    assert "150 min" in full
    assert "⭐ 9.3" in full
    assert "Rejissyor:" in full
    assert "Aktyorlar:" in full
    parsed = parse_toon_caption(full)
    assert parsed.cid == 10761
    assert parsed.q == "720p"
    assert parsed.v == 2
    assert parsed.src == "asilmedia"


def test_v2_toon_optional_fields() -> None:
    meta = _sample_meta(msg_id=4)
    block = format_toon_block(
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
        v=2,
        ts=meta.ts,
        dir=meta.dir,
        rating=meta.rating,
        pub=meta.pub,
        src=meta.src,
        likes=meta.likes,
        dislikes=meta.dislikes,
        msg_id=meta.msg_id,
        layout="stack",
    )
    assert "rating:9.3" in block
    assert "src:asilmedia" in block
    assert "msg_id:4" in block
    parsed = parse_toon_caption(block)
    assert parsed.rating == 9.3
    assert parsed.msg_id == 4


def test_parse_legacy_minimal_tokens() -> None:
    cap = parse_toon_caption("tid:as-18427 nid:18427 q:720p code:59381")
    assert cap.tid == "as-18427"
    assert cap.v == 0


def test_parse_all_valid_qualities() -> None:
    _sample_meta()
    for q in ("480p", "720p", "1080p"):
        m = _sample_meta(quality=q)
        block = format_toon_block(
            tid=m.tid,
            nid=m.nid,
            cid=m.cid,
            q=m.q,
            code=m.code,
            title=m.title,
            ct=m.ct,
            y=m.y,
            genre=m.genre,
            lang=m.lang,
            dur=m.dur,
            size=m.size,
            v=m.v,
            ts=m.ts,
        )
        assert parse_toon_caption(block).q == q


@pytest.mark.parametrize(
    "text,fragment",
    [
        ("", "empty"),
        ("tid:as-1 nid:1 q:720p", "missing keys"),
        (
            'tid:as-1 nid:1 cid:2 q:4k code:1 title:"x" ct:movie y:1 genre:g lang:uz dur:1 size:1 v:1 ts:1',
            "invalid quality",
        ),
    ],
)
def test_parse_invalid_captions(text: Any, fragment: Any) -> None:
    with pytest.raises(ToonParseError, match=fragment):
        parse_toon_caption(text)


def test_try_parse_returns_none_on_failure() -> None:
    assert try_parse_toon_caption("hello world") is None


def test_serial_fields_optional() -> None:
    block = format_toon_block(
        tid="as-1",
        nid=1,
        cid=2,
        q="720p",
        code="100",
        title="Ep",
        ct="series",
        y=2024,
        genre="Drama",
        lang="uz",
        dur=100,
        size=200,
        ts=1,
        season=1,
        ep=3,
        ep_title="Pilot",
    )
    parsed = parse_toon_caption(block)
    assert parsed.season == 1 and parsed.ep == 3 and parsed.ep_title == "Pilot"
