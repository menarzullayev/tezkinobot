"""Client IP for rate limiting (SEC4).

`get_remote_address` alone is wrong behind a reverse proxy: every client shares one bucket
(the proxy peer), or — if the peer is open — XFF is never consulted. Prefer:

  1. ``CF-Connecting-IP`` when present (Cloudflare)
  2. Rightmost N hops of ``X-Forwarded-For`` when ``TRUSTED_PROXY_COUNT`` > 0
  3. Else the direct peer (Starlette ``client.host``)
"""

from __future__ import annotations

from fastapi import Request

from app.config import get_settings


def client_ip_key(request: Request) -> str:
    """slowapi ``key_func`` — returns the rate-limit bucket key (client IP string)."""
    cf = (request.headers.get("CF-Connecting-IP") or "").strip()
    if cf:
        return cf

    settings = get_settings()
    hops = max(0, int(getattr(settings, "trusted_proxy_count", 0) or 0))
    if hops > 0:
        xff = (request.headers.get("X-Forwarded-For") or "").strip()
        if xff:
            parts = [p.strip() for p in xff.split(",") if p.strip()]
            if parts:
                # Rightmost hop is the one added by the nearest trusted proxy; take the client
                # as the entry `hops` from the right (hops=1 → last entry before our peer).
                idx = max(0, len(parts) - hops)
                return parts[idx]

    client = request.client
    if client and client.host:
        return client.host
    return "unknown"
