"""ADR-013 Faza 1b — proxy quality selector.

Covers the pure resolution helpers: `resolve_proxy_url` (which stream URL a given quality maps to, with
graceful fallback) and `_variant_labels` (the DTO's available-qualities list). Quality is an UNSIGNED variant
selector among a title's OWN authorized variants, so these are pure functions with no gate/DB dependency.
"""

import json
from types import SimpleNamespace

from app.modules.catalog.presentation.catalog import _variant_labels
from app.presentation.api.public_stream import _valid_quality, resolve_proxy_url

V = {"1080p": "u1080", "720p": "u720", "480p": "u480"}


def _entry(variants=None, stream_url=None):
    return SimpleNamespace(
        stream_variants=json.dumps(variants) if variants is not None else None,
        stream_url=stream_url,
    )


def test_valid_quality():
    assert _valid_quality("480p") == "480p"
    assert _valid_quality("1080p") == "1080p"
    assert _valid_quality("480p-2") == "480p-2"
    assert _valid_quality("1080p-3") == "1080p-3"
    assert _valid_quality("480p-2-2") == "480p-2-2"
    for bad in (None, "", "auto", "1080", "p", "4k", "480p; rm -rf", "../etc", "src1"):
        assert _valid_quality(bad) is None


def test_resolve_exact():
    assert resolve_proxy_url(_entry(V), "720p") == "u720"
    assert resolve_proxy_url(_entry(V), "480p") == "u480"


def test_resolve_nearest_lower():
    # request 1080 when only 720/480 exist -> highest that is <= requested (720)
    assert resolve_proxy_url(_entry({"720p": "u720", "480p": "u480"}), "1080p") == "u720"


def test_resolve_all_higher_gives_lowest():
    # request 480 when only 1080/720 exist -> none <= target -> LOWEST available (720), not highest (data-saver)
    assert resolve_proxy_url(_entry({"1080p": "u1080", "720p": "u720"}), "480p") == "u720"


def test_resolve_no_quality_uses_legacy_stream_url():
    assert resolve_proxy_url(_entry(V, stream_url="legacy"), None) == "legacy"
    assert resolve_proxy_url(_entry(V, stream_url="legacy"), "auto") == "legacy"  # 'auto' invalid → default


def test_resolve_no_quality_no_legacy_uses_highest_variant():
    assert resolve_proxy_url(_entry(V), None) == "u1080"


def test_resolve_invalid_quality_falls_back_to_default():
    # a bad quality token is ignored (never injected) → default path
    assert resolve_proxy_url(_entry(V, stream_url="legacy"), "9001p; drop") == "legacy"


def test_resolve_nothing_usable():
    assert resolve_proxy_url(_entry(None), "720p") is None
    assert resolve_proxy_url(_entry({}), None) is None
    assert resolve_proxy_url(_entry("not-json"), "720p") is None


def test_resolve_zortv_style_variants():
    """ZO'R TV seed map (1080/720/576) resolves like any other proxy quality set."""
    z = {
        "1080p": "https://stream8.cinerama.uz/1016/tracks-v1a1/mono.m3u8",
        "720p": "https://stream8.cinerama.uz/1016/tracks-v2a1/mono.m3u8",
        "576p": "https://stream8.cinerama.uz/1016/tracks-v3a1/mono.m3u8",
    }
    assert resolve_proxy_url(_entry(z, stream_url=z["1080p"]), "720p") == z["720p"]
    assert resolve_proxy_url(_entry(z, stream_url=z["1080p"]), "576p") == z["576p"]
    assert resolve_proxy_url(_entry(z, stream_url=z["1080p"]), None) == z["1080p"]
    assert _variant_labels(json.dumps(z)) == ["1080p", "720p", "576p"]


def test_variant_labels_sorted_high_first():
    assert _variant_labels(json.dumps({"480p": "a", "1080p": "b", "720p": "c"})) == ["1080p", "720p", "480p"]


def test_variant_labels_empty_and_invalid():
    assert _variant_labels(None) is None
    assert _variant_labels("") is None
    assert _variant_labels("{}") is None
    assert _variant_labels("not json") is None
