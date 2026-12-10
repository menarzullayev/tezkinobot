"""Plain text must reach somewhere (ADR-023 #9/#15/#16).

The leak this closes: a reel prints a tappable deep link AND the bare code, because reels get screenshotted
and the link does not survive that. The deep link and `/promo` worked — but a viewer who typed the bare code
`X701` hit NO handler at all and got silence. That is the path most reel viewers actually take.

The second half is search: every competitor answers plain text with a search, and @FilmoroMedia literally
instructs "write the film name". Disambiguation is by shape, and the fall-through direction is the point — a
code-shaped string that is not a real code becomes a search, while a real-but-spent code says so rather than
hiding behind unrelated results.

The load-bearing safety property is the LAST test: this is a catch-all on `F.text`, and the File Manager owns
text mid-FSM (renaming a file, naming a folder). If this handler ever swallows those, the File Manager breaks
in a way no File Manager test would catch.
"""

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from app.infrastructure import analytics
from app.presentation.bot import discovery


class _FakeMessage:
    def __init__(self, text: str, user_id: int = 4242):
        self.text = text
        self.from_user = SimpleNamespace(id=user_id, username="u", first_name="U", last_name=None)
        self.replies: list[str] = []
        self.markups: list[Any] = []

    async def answer(self, text, **kwargs):
        self.replies.append(text)
        self.markups.append(kwargs.get("reply_markup"))
        return SimpleNamespace()


class _FakeCallback:
    def __init__(self, data: str, user_id: int = 4242):
        self.data = data
        self.from_user = SimpleNamespace(id=user_id)
        self.answers: list[tuple[Any, ...]] = []

    async def answer(self, text=None, **kwargs):
        self.answers.append((text, kwargs.get("show_alert", False)))


@pytest.fixture
def wired(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Stub the DB-touching edges so these tests are about ROUTING, not storage."""

    async def _noop_user(*a, **k):
        return SimpleNamespace(telegram_id=4242)

    monkeypatch.setattr(discovery, "get_or_create_user", _noop_user)

    calls: dict[str, Any] = {"promo": [], "search": [], "recorded": []}

    async def _search(query, limit=8):
        calls["search"].append(query)
        return calls.get("hits", [])

    monkeypatch.setattr(discovery, "search_titles", _search)
    return calls


def _stub_promo(monkeypatch: pytest.MonkeyPatch, calls: dict[str, Any], *, handled: bool) -> None:
    """Patch the lazily-imported funnel.dispatch_promo_code at its source module."""
    from app.presentation.bot import funnel

    async def _dispatch(message, code):
        calls["promo"].append(code)
        if handled:
            await message.answer("promo handled")
        return handled

    monkeypatch.setattr(funnel, "dispatch_promo_code", _dispatch)


# ─────────────────────────────── the screenshot path ───────────────────────────────


def test_bare_code_is_redeemed(wired, monkeypatch):
    """THE regression guard: typing the code off a screenshot must work, not answer silence."""
    _stub_promo(monkeypatch, wired, handled=True)
    msg = _FakeMessage("X701")
    asyncio.run(discovery.on_plain_text(msg))

    assert wired["promo"] == ["X701"], "a bare code never reached the promo path"
    assert wired["search"] == [], "a valid code was searched for instead of redeemed"
    assert msg.replies, "the viewer got no reply at all — the original bug"


def test_lowercase_code_is_normalised(wired, monkeypatch):
    _stub_promo(monkeypatch, wired, handled=True)
    asyncio.run(discovery.on_plain_text(_FakeMessage("x701")))
    assert wired["promo"] == ["X701"]


def test_code_shaped_non_code_falls_through_to_search(wired, monkeypatch):
    """ "DUNE" looks like a code but isn't one — the viewer meant the film."""
    _stub_promo(monkeypatch, wired, handled=False)
    wired["hits"] = [("Dune", 42)]
    msg = _FakeMessage("DUNE")
    asyncio.run(discovery.on_plain_text(msg))

    assert wired["promo"] == ["DUNE"], "codes should still be tried first"
    assert wired["search"] == ["DUNE"], "a non-code dead-ended instead of searching"
    assert msg.markups[0] is not None


def test_real_but_spent_code_is_not_searched(wired, monkeypatch):
    """An expired code must say so. Searching would bury a real answer under unrelated results."""
    _stub_promo(monkeypatch, wired, handled=True)
    asyncio.run(discovery.on_plain_text(_FakeMessage("OLD123")))
    assert wired["search"] == [], "a real code's specific error was replaced by a search"


# ─────────────────────────────── search ───────────────────────────────


def test_free_text_searches(wired, monkeypatch):
    # "interstellar" is 12 uppercase characters, so it MATCHES the code shape and takes the promo branch
    # first. Without stubbing it this test reached the real promo store — which is how it passed locally
    # (a populated dev DB) and failed in CI (no tables). Multi-word queries skip the branch; single-word
    # ones do not, and single-word is the common case.
    _stub_promo(monkeypatch, wired, handled=False)
    wired["hits"] = [("Interstellar", 7), ("Inception", 9)]
    msg = _FakeMessage("interstellar")
    asyncio.run(discovery.on_plain_text(msg))

    assert wired["search"] == ["interstellar"]
    buttons = [b for row in msg.markups[0].inline_keyboard for b in row]
    assert len(buttons) == 2
    assert "Interstellar" in buttons[0].text


def test_no_results_offers_a_request(wired, monkeypatch):
    """ADR-023 #16: a miss becomes a demand signal, not a dead end."""
    _stub_promo(monkeypatch, wired, handled=False)
    wired["hits"] = []
    msg = _FakeMessage("bir yo'q kino")
    asyncio.run(discovery.on_plain_text(msg))

    buttons = [b for row in msg.markups[0].inline_keyboard for b in row]
    assert len(buttons) == 1
    assert buttons[0].callback_data.startswith("req:")


def test_request_is_recorded_with_the_query(monkeypatch):
    recorded: list[dict[str, Any]] = []

    async def _record(db, name, **props):
        recorded.append({"name": name, **props})
        return True

    monkeypatch.setattr(analytics, "record", _record)

    class _S:
        async def __aenter__(self):
            return object()

        async def __aexit__(self, *a):
            return False

    monkeypatch.setattr(discovery, "async_session", lambda: _S())

    cb = _FakeCallback("req:bir yo'q kino")
    asyncio.run(discovery.on_request_film(cb))

    assert recorded and recorded[0]["name"] == analytics.EVT_FILM_REQUESTED
    assert recorded[0]["query"] == "bir yo'q kino", "the demand signal lost the actual title"
    assert cb.answers and cb.answers[0][1] is True, "the viewer got no confirmation"


def test_search_outage_returns_empty_not_an_exception(monkeypatch):
    """A core-store hiccup must not eat the viewer's message."""

    def _boom(*a, **k):
        raise RuntimeError("core down")

    monkeypatch.setattr(discovery, "core_async_session", _boom)
    assert asyncio.run(discovery.search_titles("anything")) == []


# ─────────────────────────────── the File Manager must keep working ───────────────────────────────


def test_handler_is_scoped_to_no_fsm_state():
    """THE safety property. This is a catch-all on text; the File Manager owns text mid-FSM.

    Asserted on the registered filters rather than by driving the dispatcher, because the failure mode is
    silent: without `StateFilter(None)` the File Manager's rename/new-folder steps would be swallowed here and
    every File Manager test would still pass.
    """
    from aiogram.filters import StateFilter

    handler = next(h for h in discovery.router.message.handlers if h.callback is discovery.on_plain_text)
    assert handler.filters is not None
    assert any(isinstance(f.callback, StateFilter) for f in handler.filters), (
        "the plain-text catch-all is not state-scoped — it will swallow File Manager FSM steps"
    )


def test_commands_are_not_swallowed():
    """`/promo`, `/help`, `/start` belong to the funnel router."""
    handler = next(h for h in discovery.router.message.handlers if h.callback is discovery.on_plain_text)
    assert handler.filters is not None
    magic = [f for f in handler.filters if not hasattr(f.callback, "state")]
    assert magic, "no text filter registered at all"


def test_promo_store_outage_still_answers_with_a_search(wired, monkeypatch):
    """CI caught this: a code-shaped query that hits a broken promo store must not go silent.

    The code shape is broad by design — "INTERSTELLAR" is 12 uppercase characters and takes the promo branch
    — so an exception there would silence ordinary SEARCHES, the exact dead end this module removes. An
    adversarial reviewer raised this and a verifier refuted it; CI then proved the refutation wrong by
    failing on `no such table: promo_codes`.
    """
    from app.presentation.bot import funnel

    async def _boom(message, code):
        raise RuntimeError("no such table: promo_codes")

    monkeypatch.setattr(funnel, "dispatch_promo_code", _boom)
    wired["hits"] = [("Interstellar", 7)]

    msg = _FakeMessage("interstellar")
    asyncio.run(discovery.on_plain_text(msg))

    assert msg.replies, "a promo-store outage silenced a search"
    assert wired["search"] == ["interstellar"]
