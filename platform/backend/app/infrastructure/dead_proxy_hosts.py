"""Known-dead proxy CDN hostnames (NXDOMAIN / permanently unavailable).

Used by AsilMedia ingest (skip at write), catalog watchability, and /v1/play
resolution so titles do not advertise or 302 to hosts that cannot resolve.

Keep this list hostnames only (no scheme/path). Extend when DNS confirms NXDOMAIN
or equivalent permanent failure (e.g. host resolves but all AsilMedia mirrors 404).
Do not add temporarily flaky hosts.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

# Confirmed dead as of 2026-08-10:
# - mytube / kinohit / netco: NXDOMAIN
# - vikingfile.com: DNS ok but AsilMedia mirror links return HTTP 404 (verified as-18427)
# - tasix.me: DNS resolves but TCP/443 connect times out (verified as-7926 / title 10739)
DEAD_PROXY_HOSTS = frozenset(
    {
        "mobi.mytube.uz",
        "cache.mytube.uz",
        "d3.kinohit.uz",
        "ftp5.netco.uz",
        "vikingfile.com",
        "www.vikingfile.com",
        "tasix.me",
        "www.tasix.me",
    }
)


def hostname_of(url: str) -> str | None:
    """Return lowercase hostname for an absolute http(s) URL, else None."""
    if not isinstance(url, str) or not url.strip():
        return None
    try:
        host = urlparse(url.strip()).hostname
    except ValueError:
        return None
    return host.lower() if host else None


def is_dead_proxy_host(host: str | None) -> bool:
    if not host:
        return False
    return host.lower() in DEAD_PROXY_HOSTS


def is_dead_proxy_url(url: Any) -> bool:
    """True when `url` points at a denylisted proxy host."""
    if not isinstance(url, str):
        return False
    return is_dead_proxy_host(hostname_of(url))


def filter_live_stream_map(streams: dict[str, str]) -> dict[str, str]:
    """Drop denylisted URLs from a quality→url map."""
    return {q: u for q, u in streams.items() if isinstance(u, str) and u and not is_dead_proxy_url(u)}


def proxy_urls_all_dead(stream_url: str | None, stream_variants_json: str | None) -> bool:
    """True when every known proxy URL for a title is denylisted (or there are none usable).

    Used by the catalog watch bridge: a row with only dead hosts must not be `is_watchable`.
    """
    urls: list[str] = []
    if isinstance(stream_url, str) and stream_url.strip():
        urls.append(stream_url.strip())
    if stream_variants_json:
        try:
            import json

            parsed = json.loads(stream_variants_json)
            if isinstance(parsed, dict):
                urls.extend(u for u in parsed.values() if isinstance(u, str) and u.strip())
        except ValueError, TypeError:
            pass
    if not urls:
        return True
    return all(is_dead_proxy_url(u) for u in urls)
