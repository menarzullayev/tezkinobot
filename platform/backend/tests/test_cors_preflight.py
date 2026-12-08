"""CORS preflight for the split-origin Mini App (ADR-020 topology).

The cinema SPA is served from Cloudflare Pages (tezkino.bugvector.uz) and calls the backend on a DIFFERENT
origin (api.bugvector.uz), so every request carrying a non-simple header is preflighted. While the SPA sat
behind the same nginx there was no preflight at all — which is why an incomplete `allow_headers` list stayed
invisible until the split-origin move and then broke favorites, resume AND /v1/ticket at once.

These tests pin the contract at the middleware, not at a route: a preflight is answered before routing, so a
missing header name fails with 400 no matter how healthy the endpoint behind it is.
"""

import httpx
from fastapi.testclient import TestClient

from app.main import app

_ORIGIN = "https://tezkino.bugvector.uz"
client = TestClient(app)


def _preflight(path: str, method: str, request_headers: str) -> httpx.Response:
    response: httpx.Response = client.options(
        path,
        headers={
            "Origin": _ORIGIN,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": request_headers,
        },
    )
    return response


def test_preflight_allows_the_mini_app_viewer_header():
    """X-Telegram-Init-Data is the Mini-App viewer identity (ADR-011 §4).

    Without it in allow_headers the browser never sends the actual request: /v1/ticket, /api/me/favorites and
    /api/me/resume all fail at the preflight with 400. Regression guard for exactly that outage.
    """
    for path, method in (
        ("/v1/ticket", "POST"),
        ("/api/me/favorites", "GET"),
        ("/api/me/resume", "GET"),
    ):
        response = _preflight(path, method, "content-type,x-telegram-init-data")
        assert response.status_code == 200, f"{path} preflight rejected: {response.status_code}"
        allowed = response.headers.get("access-control-allow-headers", "").lower()
        assert "x-telegram-init-data" in allowed, f"{path}: viewer header not echoed back ({allowed!r})"


def test_preflight_allows_range_for_the_player():
    """The <video> element sends Range; the play path must survive its preflight too."""
    response = _preflight("/v1/ticket", "POST", "range")
    assert response.status_code == 200
    assert "range" in response.headers.get("access-control-allow-headers", "").lower()


def test_preflight_rejects_an_unknown_origin():
    """allow_origins stays an allowlist — a foreign origin must NOT be echoed back."""
    response = client.options(
        "/v1/ticket",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert response.headers.get("access-control-allow-origin") != "https://evil.example"


def test_preflight_allows_pages_dev_production_alias():
    response = client.options(
        "/api/catalog/10739",
        headers={
            "Origin": "https://tezkino.pages.dev",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "https://tezkino.pages.dev"


def test_preflight_allows_pages_preview_hash_origin():
    """Wrangler preview URLs are https://<hash>.tezkino.pages.dev — matched via allow_origin_regex."""
    origin = "https://e1019206.tezkino.pages.dev"
    response = client.options(
        "/api/catalog/10739",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert response.status_code == 200, response.text
    assert response.headers.get("access-control-allow-origin") == origin
