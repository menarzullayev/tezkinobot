"""The funnel must answer immediately — no artificial latency (PO decision, 2026-07-20).

History: `typed_answer` mimicked a human operator — mark seen, show a TYPING action, sleep, then reply. Its
band claimed to scale with reply length but saturated at 91 characters, so every funnel reply paused a flat
2.5s against ~100ms of real server work. The PO chose maximum speed, so the helper was removed and `/start`,
both promo branches and `/help` now call `message.answer` directly.

WHAT GUARDS THE DECISION, and why in this order:

1. `test_no_pre_send_calls_to_the_bot` is the real guard. The deleted helper's effects — the seen-tick, the
   TYPING action and the sleep — all lived behind `if bot is not None:`, so asserting that the handler makes
   NO calls on the bot before replying catches a verbatim restoration deterministically, with no timing
   involved. This is the most likely regression by far: someone reverts the commit.

2. The wall-clock tests are the backstop for a pause introduced some *other* way — an inline `asyncio.sleep`,
   a new helper, a slow decorator — that never touches the bot object.

An earlier version of this file used `bot = None` in the fake and stubbed the reply text to 12 characters.
Both choices independently blinded it: a restored helper hit the `bot is None` no-op path and returned in
0.2ms, and even with a live bot a 12-character text yields a 0.33s pause, under the threshold. It passed
against the exact code it was written to forbid. Hence the stub bot below, and real catalog copy — a guard
must exercise the path production takes.
"""

import asyncio
import time
from types import SimpleNamespace

import pytest

from app.modules.access_entitlement.infrastructure.promo import PromoStatus
from aiogram.types import Message
from typing import Any, cast
from app.presentation.bot import funnel as funnel_mod
from app.presentation.bot import onboarding as onboarding_mod
from app.presentation.bot import i18n
from app.presentation.bot.i18n import t

# Well clear of any scheduling hiccup, far under the 1.2-2.5s pause this replaced.
MAX_HANDLER_SECONDS = 0.5


class _StubBot:
    """Records the pre-send calls the deleted effect used to make, instead of silently absorbing them.

    The removed helper's own comment noted `message.bot` is "always bound while a handler is running", so a
    bound bot — not None — is the production shape.
    """

    def __init__(self):
        self.calls: list[str] = []

    async def send_chat_action(self, *a, **k):
        self.calls.append("send_chat_action")

    async def read_business_message(self, *a, **k):
        self.calls.append("read_business_message")


class _FakeMessage:
    def __init__(self, user_id=555):
        self.from_user = SimpleNamespace(id=user_id, username="u", first_name="U", last_name=None)
        self.chat = SimpleNamespace(id=user_id)
        self.business_connection_id = None
        self.message_id = 1
        self.bot = _StubBot()
        self.replies: list[str] = []

    async def answer(self, text, **kwargs):
        self.replies.append(text)
        return SimpleNamespace()


@pytest.fixture
def real_copy_funnel(monkeypatch):
    """Stub only the DB, and hand back the REAL cold-start copy.

    Length matters: the pause was length-proportional, so a short placeholder would understate it. `start.cold`
    is ~356 characters, which under the deleted band is a 1.19s pause — comfortably over the threshold.
    """
    token = i18n.set_locale("uz")
    real_text = t("start.cold", channel="@tezkinotop")
    i18n.reset_locale(token)

    async def _resolve(*a, **k):
        return SimpleNamespace(telegram_id=555), True

    async def _build(*a, **k):
        return real_text, None

    monkeypatch.setattr(funnel_mod, "resolve_user", _resolve)
    monkeypatch.setattr(onboarding_mod, "build", _build)
    return real_text


def _run(handler: Any) -> tuple[float, _FakeMessage]:
    msg = _FakeMessage()
    started = time.perf_counter()
    asyncio.run(handler(msg))
    return time.perf_counter() - started, msg


# ─────────────────────────────── 1. the deterministic guard ───────────────────────────────


def test_no_pre_send_calls_to_the_bot(real_copy_funnel):
    """THE regression guard. Every effect of the removed helper ran through the bot object first."""
    _, msg = _run(funnel_mod.start_plain)
    assert msg.replies, "the handler sent no reply at all"
    assert msg.bot.calls == [], (
        f"/start made pre-send bot calls {msg.bot.calls} — the typing effect is back in the funnel"
    )


def test_help_makes_no_pre_send_calls_to_the_bot():
    _, msg = _run(funnel_mod.help_command)
    assert msg.replies
    assert msg.bot.calls == [], f"/help made pre-send bot calls {msg.bot.calls} — the typing effect is back"


# ─────────────────────────────── 2. wall-clock backstop ───────────────────────────────


def test_start_answers_without_an_artificial_pause(real_copy_funnel):
    """Backstop for a pause added without touching the bot (inline sleep, new helper, slow decorator).

    First contact sends TWO messages by design (ADR-023 #14): the welcome carries the inline CTAs, and a
    second short message installs the persistent menu — Telegram allows one markup per message and the inline
    row wins that slot. The timing budget covers BOTH, which is the stricter check.
    """
    elapsed, msg = _run(funnel_mod.start_plain)
    assert msg.replies[0] == real_copy_funnel, "the welcome copy is no longer the first thing sent"
    assert len(msg.replies) == 2, f"expected welcome + menu install, got {len(msg.replies)} message(s)"
    assert elapsed < MAX_HANDLER_SECONDS, (
        f"/start took {elapsed:.2f}s on real copy with the DB stubbed — an artificial delay is back"
    )


def test_help_answers_without_an_artificial_pause():
    elapsed, msg = _run(funnel_mod.help_command)
    assert msg.replies
    assert elapsed < MAX_HANDLER_SECONDS, f"/help took {elapsed:.2f}s — an artificial delay is back"


# ─────────────────────────────── 3. the promo branches ───────────────────────────────


@pytest.mark.parametrize("ok", [True, False])
def test_promo_branches_answer_without_a_pause(monkeypatch, ok):
    """Both promo replies were `typed_answer` call sites too — the funnel's payoff moment.

    `_web_app_button` mints an auth token (a real DB round trip), so it is stubbed: this asserts the absence
    of *theatre*, not the cost of legitimate work.
    """
    from aiogram.types import InlineKeyboardButton

    async def _redeem(*a, **k):
        # `status` is part of PromoOutcome (ADR-023 #9): it separates "not a code at all" — which falls
        # through to search — from "a real code that failed". EXPIRED keeps this test on the branch it is
        # actually about: a code that resolves and answers, with no theatre in between.
        return SimpleNamespace(ok=ok, message="promo javobi", status=PromoStatus.EXPIRED)

    async def _button(*a, **k):
        return InlineKeyboardButton(text="watch", url="https://x.example")

    monkeypatch.setattr(funnel_mod, "redeem_promo", _redeem)
    monkeypatch.setattr(funnel_mod, "_web_app_button", _button)

    msg = _FakeMessage()
    started = time.perf_counter()
    asyncio.run(funnel_mod._dispatch_promo(cast(Message, msg), "CODE123"))
    elapsed = time.perf_counter() - started

    assert msg.replies == ["promo javobi"]
    assert msg.bot.calls == [], f"promo (ok={ok}) made pre-send bot calls {msg.bot.calls} — the effect is back"
    assert elapsed < MAX_HANDLER_SECONDS
