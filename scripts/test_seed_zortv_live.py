"""Unit tests for scripts/seed_zortv_live.py pure draft factory (no DB)."""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if f"{str(_ROOT)}/core/src" not in sys.path:
    sys.path.insert(0, f"{str(_ROOT)}/core/src")

from scripts.seed_zortv_live import (  # noqa: E402
    DEFAULT_STREAM,
    NUMERIC_ID,
    STREAM_VARIANTS,
    TEZKINO_ID,
    build_draft,
    draft_as_dict,
)


def test_build_draft_ids_and_hls_urls():
    d = build_draft()
    assert d.custom_code == TEZKINO_ID == "live-zortv"
    assert d.numeric_id == NUMERIC_ID == 91016
    assert d.source_type == "proxy"
    assert d.access_policy == "free_public"
    assert d.stream_url == DEFAULT_STREAM
    assert d.stream_url.endswith(".m3u8")
    assert set(d.stream_variants) == {"1080p", "720p", "576p"}
    assert d.stream_variants == STREAM_VARIANTS
    assert all(u.endswith(".m3u8") for u in d.stream_variants.values())
    assert "1016" in d.stream_url


def test_draft_as_dict_round_trip_shape():
    payload = draft_as_dict(build_draft())
    assert payload["custom_code"] == "live-zortv"
    assert payload["stream_variants"]["1080p"].endswith("/tracks-v1a1/mono.m3u8")
    assert payload["genre"] == "Jonli TV"
