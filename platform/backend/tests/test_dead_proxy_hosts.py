"""Known-dead proxy CDN denylist — ingest filter, play resolve, watch bridge."""

import json
from types import SimpleNamespace

from scripts.ingest_asilmedia import all_streams, pick_stream, transform_record

from app.infrastructure.dead_proxy_hosts import (
    DEAD_PROXY_HOSTS,
    filter_live_stream_map,
    is_dead_proxy_url,
    proxy_urls_all_dead,
)
from app.modules.catalog.presentation.catalog import _variant_labels
from app.presentation.api.public_stream import resolve_proxy_url


def test_denylist_hosts_cover_scope_b():
    assert "mobi.mytube.uz" in DEAD_PROXY_HOSTS
    assert "cache.mytube.uz" in DEAD_PROXY_HOSTS
    assert "d3.kinohit.uz" in DEAD_PROXY_HOSTS
    assert "ftp5.netco.uz" in DEAD_PROXY_HOSTS
    assert "vikingfile.com" in DEAD_PROXY_HOSTS
    assert "www.vikingfile.com" in DEAD_PROXY_HOSTS
    assert "tasix.me" in DEAD_PROXY_HOSTS
    assert "www.tasix.me" in DEAD_PROXY_HOSTS


def test_is_dead_proxy_url():
    assert is_dead_proxy_url("http://mobi.mytube.uz/v7/x.mp4") is True
    assert is_dead_proxy_url("https://cache.mytube.uz/a.mp4") is True
    assert is_dead_proxy_url("https://vikingfile.com/d/abc/x.mp4") is True
    assert is_dead_proxy_url("https://tasix.me/uploadr1/videos/2019/04/x_360p_converted.mp4") is True
    assert is_dead_proxy_url("https://fayllar1.ru/film.mp4") is False
    assert is_dead_proxy_url("not-a-url") is False


def test_proxy_urls_all_dead():
    assert proxy_urls_all_dead("http://mobi.mytube.uz/a.mp4", None) is True
    variants = json.dumps(
        {
            "src1": "http://mobi.mytube.uz/a.mp4",
            "src2": "http://mobi.mytube.uz/a.mp4",
        }
    )
    assert proxy_urls_all_dead("http://mobi.mytube.uz/a.mp4", variants) is True
    mixed = json.dumps(
        {
            "src1": "http://mobi.mytube.uz/a.mp4",
            "720p": "https://fayllar1.ru/ok.mp4",
        }
    )
    assert proxy_urls_all_dead("http://mobi.mytube.uz/a.mp4", mixed) is False


def test_pick_stream_skips_dead_hosts():
    assert pick_stream({"src1": "http://mobi.mytube.uz/a.mp4"}) == (None, None)
    url, q = pick_stream(
        {
            "src1": "http://mobi.mytube.uz/a.mp4",
            "720p": "https://cdn.example/ok.mp4",
        }
    )
    assert q == "720p"
    assert url == "https://cdn.example/ok.mp4"
    assert all_streams({"src1": "http://cache.mytube.uz/x.mp4"}) == {}


def test_transform_skips_when_only_dead_streams():
    from scripts.ingest_asilmedia import Skip

    out = transform_record(
        {
            "id": "3874",
            "title": "Test Film 2018",
            "categories": ["zarfilm"],
            "streams": {
                "src1": "http://mobi.mytube.uz/v7/E/x.mp4",
                "src2": "http://mobi.mytube.uz/v7/E/x.mp4",
            },
            "year": 2018,
        }
    )
    assert isinstance(out, Skip)
    assert out.reason == "no_stream"


def test_resolve_proxy_url_skips_dead():
    entry = SimpleNamespace(
        stream_variants=json.dumps(
            {
                "src1": "http://mobi.mytube.uz/a.mp4",
                "720p": "https://cdn.example/ok.mp4",
            }
        ),
        stream_url="http://mobi.mytube.uz/a.mp4",
    )
    # "src1" is not a valid quality token → default path skips dead stream_url → live 720p
    assert resolve_proxy_url(entry, "src1") == "https://cdn.example/ok.mp4"
    assert resolve_proxy_url(entry, None) == "https://cdn.example/ok.mp4"

    dead_only = SimpleNamespace(
        stream_variants=json.dumps({"src1": "http://mobi.mytube.uz/a.mp4"}),
        stream_url="http://mobi.mytube.uz/a.mp4",
    )
    assert resolve_proxy_url(dead_only, None) is None


def test_resolve_proxy_url_skips_vikingfile_prefers_fayllar_server_tag():
    """as-18427 shape: primary vikingfile 404s; AsilMedia servers live on fayllar1.ru."""
    entry = SimpleNamespace(
        stream_variants=json.dumps(
            {
                "1080p": "https://vikingfile.com/d/x/1080.mp4",
                "720p": "https://vikingfile.com/d/x/720.mp4",
                "480p": "https://vikingfile.com/d/x/480.mp4",
                "480p-2": "https://fayllar1.ru/36/kinolar/480.mp4",
                "1080p-2": "https://fayllar1.ru/15/kinolar/1080.mp4",
            }
        ),
        stream_url="https://vikingfile.com/d/x/1080.mp4",
    )
    assert resolve_proxy_url(entry, None) == "https://fayllar1.ru/15/kinolar/1080.mp4"
    assert resolve_proxy_url(entry, "1080p") == "https://fayllar1.ru/15/kinolar/1080.mp4"
    assert resolve_proxy_url(entry, "480p-2") == "https://fayllar1.ru/36/kinolar/480.mp4"
    assert resolve_proxy_url(entry, "480p") == "https://fayllar1.ru/36/kinolar/480.mp4"


def test_variant_labels_omit_dead():
    raw = json.dumps(
        {
            "src1": "http://mobi.mytube.uz/a.mp4",
            "720p": "https://cdn.example/ok.mp4",
        }
    )
    assert _variant_labels(raw) == ["720p"]
    assert _variant_labels(json.dumps({"src1": "http://mobi.mytube.uz/a.mp4"})) is None


def test_variant_labels_omit_non_quality_keys():
    # Live URL but crawl key `src1` is not a playable quality token.
    assert _variant_labels(json.dumps({"src1": "https://cdn.example/ok.mp4"})) is None
    assert _variant_labels(json.dumps({"src1": "https://cdn.example/a.mp4", "480p": "https://cdn.example/b.mp4"})) == [
        "480p"
    ]


def test_filter_live_stream_map():
    assert filter_live_stream_map({"a": "http://mobi.mytube.uz/x", "b": "https://ok.example/y"}) == {
        "b": "https://ok.example/y"
    }
