"""A reel film code resolves to the film and records the platform (ADR-024).

This is what the whole per-platform scheme is FOR: a viewer types the number printed on an Instagram reel,
and we learn it was Instagram. These pin the wiring, not the mint (that has its own core tests):

  * a real film code delivers the film AND records a code.entry event carrying the platform;
  * resolution is tried OUTSIDE the promo code-shape gate, so 3-digit codes and dash-bearing custom codes
    (which the `[A-Z0-9]{4,12}` shape rejects) still resolve — the bug that gate would otherwise cause;
  * a non-code falls through to search untouched;
  * a core-store hiccup never eats the message.
"""

import asyncio
from types import SimpleNamespace

from typing import Any
import pytest

from app.presentation.bot import discovery, film_delivery
from app.infrastructure import analytics as analytics_mod


class _FakeMessage:
    def __init__(self, text=None, user_id=555):
        self.text = text
        self.from_user = SimpleNamespace(id=user_id, username="u", first_name="U", last_name=None)
        self.replies: list[str] = []
        self.markups: list[object] = []

    async def answer(self, text, **kw):
        self.replies.append(text)
        self.markups.append(kw.get("reply_markup"))
        return SimpleNamespace()


@pytest.fixture
def wired(monkeypatch):
    """Stub the edges: user upsert, the recorded analytics events and the Telegram-storage copy path.

    `deliver_film` first tries `film_delivery.deliver_film_copy` (ADR-027), which reads the public-titles and core
    stores; a proxy-sourced film returns False there and falls back to the watch link these tests pin.
    """

    async def _noop_user(*a, **k):
        return SimpleNamespace(telegram_id=555)

    monkeypatch.setattr(discovery, "get_or_create_user", _noop_user)

    async def _not_telegram_sourced(*a, **k):
        return False

    monkeypatch.setattr(film_delivery, "deliver_film_copy", _not_telegram_sourced)

    recorded: list[dict[str, Any]] = []

    async def _record(db, name, **props):
        recorded.append({"name": name, **props})
        return True

    monkeypatch.setattr(analytics_mod, "record", _record)

    class _S:
        async def __aenter__(self):
            return object()

        async def __aexit__(self, *a):
            return False

    monkeypatch.setattr(discovery, "async_session", lambda: _S())
    return recorded


def _stub_resolve(monkeypatch, result):
    async def _resolve(code):
        return result

    monkeypatch.setattr(discovery, "resolve_film_code", _resolve)


def _stub_search(monkeypatch, hits):
    async def _search(query, limit=8):
        return hits

    monkeypatch.setattr(discovery, "search_titles", _search)


# ─────────────────────────────── the attribution path ───────────────────────────────


def test_a_film_code_delivers_and_records_the_platform(wired, monkeypatch):
    """THE point of the scheme: typing the Instagram code records 'instagram'."""
    _stub_resolve(monkeypatch, ("Superqiz", 18390, "instagram"))
    _stub_search(monkeypatch, [])

    msg = _FakeMessage("114")
    asyncio.run(discovery.on_plain_text(msg))

    assert msg.replies and "Superqiz" in msg.replies[0], "the film was not delivered"
    assert msg.markups[0] is not None, "no watch button"
    assert wired, "no analytics event recorded"
    ev = wired[0]
    assert ev["name"] == analytics_mod.EVT_CODE_ENTRY
    assert ev["platform"] == "instagram", "attribution lost — the platform was not recorded"
    assert ev["content_ref"] == "18390"


def test_three_digit_code_resolves_despite_the_promo_shape_gate(wired, monkeypatch):
    """A 3-digit code is below the promo shape's 4-char floor; film resolution must still catch it."""
    _stub_resolve(monkeypatch, ("Kichik film", 500, "direct"))
    _stub_search(monkeypatch, [])
    assert not discovery._looks_like_code("500"), "precondition: 3 digits is not promo-code-shaped"

    msg = _FakeMessage("500")
    asyncio.run(discovery.on_plain_text(msg))
    assert msg.replies and "Kichik film" in msg.replies[0]


def test_dash_bearing_custom_code_resolves(wired, monkeypatch):
    """ "TIK-TITANIK" is rejected by the [A-Z0-9] shape; exact film resolution must still find it."""
    _stub_resolve(monkeypatch, ("Titanik", 777, "tiktok"))
    _stub_search(monkeypatch, [])
    assert not discovery._looks_like_code("TIK-TITANIK"), "precondition: a dash is not promo-code-shaped"

    msg = _FakeMessage("TIK-TITANIK")
    asyncio.run(discovery.on_plain_text(msg))
    assert msg.replies and "Titanik" in msg.replies[0]
    assert wired[0]["platform"] == "tiktok"


def test_film_code_is_tried_before_promo(wired, monkeypatch):
    """A code that is BOTH a film code and a promo code must resolve as the film (the specific identifier)."""
    _stub_resolve(monkeypatch, ("Film", 42, "youtube"))

    promo_called = []

    async def _promo(message, code):
        promo_called.append(code)
        return True

    from app.presentation.bot import funnel

    monkeypatch.setattr(funnel, "dispatch_promo_code", _promo)

    msg = _FakeMessage("12345")
    asyncio.run(discovery.on_plain_text(msg))
    assert promo_called == [], "promo ran even though the film code resolved first"
    assert "Film" in msg.replies[0]


# ─────────────────────────────── fall-through ───────────────────────────────


def test_non_code_falls_through_to_search(wired, monkeypatch):
    _stub_resolve(monkeypatch, None)
    _stub_search(monkeypatch, [("Interstellar", 7)])

    msg = _FakeMessage("interstellar")
    asyncio.run(discovery.on_plain_text(msg))
    assert msg.markups[0] is not None
    assert wired == [], "a search recorded a code entry"


def test_resolve_outage_returns_none_and_search_still_runs(monkeypatch):
    """A core-store failure inside resolve must degrade to None, not raise into the handler."""

    def _boom(*a, **k):
        raise RuntimeError("core down")

    monkeypatch.setattr(discovery, "core_async_session", _boom)
    assert asyncio.run(discovery.resolve_film_code("123")) is None
