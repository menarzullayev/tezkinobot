"""Admin /getme — the FLEET section (id="fleet", 🛰): multi-bot roster + notification-queue ops (#18/#19/#20).

Covers, against fakes (no live bot / no live Bot-API):

* #18 roster render — per-token get_me + get_webhook_info probe, the rolled-up ``N/M reachable`` headline, a bad
  token degrading to a ❌ line without blanking the panel, the collapsed roster blockquote, and the "no tokens" case;
* #19 backlog — the per-status queue health line, the 'unavailable' degrade, and the drain action (confirm-guard →
  the real drainer, audit, re-render, and the drainer erroring degrading to a toast, never a crash);
* #20 refresh-all — the confirm-guard, the fan-out over every token, a failed helper degrading to a ❌ without
  aborting the rest, the per-fan-out audit, and the re-render;
* the fail-closed admin re-check on EVERY fleet callback (a demoted admin's stale keyboard does nothing).

The fleet's throwaway probe/refresh Bots are monkeypatched via the module-level ``_probe_bot`` / ``_refresh_bot``
factories, and the real DB/drainer surfaces via ``_backlog_counts`` / ``drain_notification_jobs`` monkeypatches, so
the tests stay offline.
"""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from app.presentation.bot import i18n
from app.presentation.bot.admin import panel
from app.presentation.bot.admin.panel import _CB_NAV_PREFIX, getme_navigate
from app.presentation.bot.admin.sections import fleet as fleet_section
from app.presentation.bot.markup import md_to_html


# ── Seed this section's i18n into the live catalog AT IMPORT (simulate the integrate-phase .po merge). ─────────────
#
# The section authors its ``getme.fleet.*`` keys in ``_i18n/fleet.json``; the integrate phase merges them into the
# shipped ``.po``. Until then ``t()`` KeyErrors on a key present in NO catalog — and the shell renders EVERY
# registered section's nav-button TITLE via raw ``t()``, so once ``fleet`` self-registers (it does, at package import)
# ``getme.sec.fleet.title`` MUST resolve or ANY dashboard render breaks — including in the shell's own test module.
# Seeding at MODULE IMPORT (pytest imports every test module during collection, before running any test) makes the
# keys resolvable for the whole session, mirroring the post-integrate state — regardless of module interleaving.
def _seed_fleet_i18n() -> None:
    strings = json.loads((Path(fleet_section.__file__).parent / "_i18n" / "fleet.json").read_text(encoding="utf-8"))
    tr = i18n._TRANSLATIONS[i18n.DEFAULT_LOCALE]
    catalog: dict[str, str] = cast(Any, tr)._catalog
    catalog.update({k: v["uz"] for k, v in strings.items() if k not in catalog})
    i18n._REFERENCE_KEYS = i18n._REFERENCE_KEYS | frozenset(strings.keys())


_seed_fleet_i18n()


# ─────────────────────────────── probe/refresh Bot fakes ───────────────────────────────


class _FakeProbeBot:
    """A throwaway probe Bot: canned get_me / get_webhook_info, and a closable session (leak check)."""

    def __init__(self, *, me=True, username="helperbot", bot_id=111, webhook=False, boom=None):
        self._me = me
        self._username = username
        self._bot_id = bot_id
        self._webhook = webhook
        self._boom = boom  # "me" | "webhook" | "both" — which probe raises
        self.session = SimpleNamespace(closed=False, close=self._close)

    async def _close(self):
        self.session.closed = True

    async def get_me(self):
        if self._boom in ("me", "both"):
            raise RuntimeError("token revoked")
        return SimpleNamespace(id=self._bot_id, username=self._username, first_name="Helper")

    async def get_webhook_info(self):
        if self._boom in ("webhook", "both"):
            raise RuntimeError("webhook probe down")
        return SimpleNamespace(url="https://hook" if self._webhook else "", pending_update_count=0)


class _FakeRefreshBot:
    """A throwaway refresh Bot: records the config writes (set_my_commands / set_chat_menu_button) or raises."""

    def __init__(self, *, boom=False):
        self._boom = boom
        self.set_commands_calls: list[dict[str, Any]] = []
        self.set_menu_calls: list[dict[str, Any]] = []
        self.session = SimpleNamespace(closed=False, close=self._close)

    async def _close(self):
        self.session.closed = True

    async def set_my_commands(self, commands, *, scope=None, language_code=None):
        if self._boom:
            from aiogram.exceptions import TelegramUnauthorizedError

            raise TelegramUnauthorizedError(method=cast(Any, SimpleNamespace()), message="Unauthorized")
        self.set_commands_calls.append({"language_code": language_code})

    async def set_chat_menu_button(self, *, chat_id=None, menu_button):
        self.set_menu_calls.append({"chat_id": chat_id, "menu_button": menu_button})


# Reuse the shell's live-bot fake (get_me/webhook/stars/db) for the callback.bot the shared gather runs on, plus
# the send-boundary markup-balance assertion (an unbalanced tag crashes the real edit).
from test_admincmd import _assert_balanced, _FakeBot, _FakeCallback


def _set_tokens(monkeypatch, tokens):
    """Set the fleet token roster via the SOURCE settings fields (``all_bot_tokens`` is a read-only property).

    The property is ``[telegram_bot_token] + telegram_helper_bot_tokens`` (comma-split), so the main token is the
    first entry and the rest go into the helper CSV. An empty list clears both.
    """
    main = tokens[0] if tokens else ""
    helpers = ",".join(tokens[1:]) if len(tokens) > 1 else ""
    monkeypatch.setattr(fleet_section.settings, "telegram_bot_token", main)
    monkeypatch.setattr(fleet_section.settings, "telegram_helper_bot_tokens_str", helpers)


def _nav(bot, monkeypatch, *, tokens=None):
    """Navigate to the fleet sub-panel and return the rendered HTML of the in-place edit."""
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    if tokens is not None:
        _set_tokens(monkeypatch, tokens)
    cb = _FakeCallback(777, bot, data=f"{_CB_NAV_PREFIX}fleet")
    asyncio.run(getme_navigate(cb))
    return md_to_html(cb.message.edits[-1]["text"])


# ─────────────────────────────── registration ───────────────────────────────


def test_fleet_registered_with_reserved_slot():
    from app.presentation.bot.admin.sections import SECTIONS

    sec = SECTIONS["fleet"]
    assert sec.icon == "🛰" and sec.order == 60
    assert sec.title_key == "getme.sec.fleet.title"


# ─────────────────────────────── #18 roster render ───────────────────────────────


def test_roster_headline_all_reachable(monkeypatch):
    # Two reachable tokens → "2/2 reachable" with the ✅ prefix, and both roster lines rendered.
    monkeypatch.setattr(fleet_section, "_probe_bot", lambda tok: _FakeProbeBot(username=tok, webhook=True))
    monkeypatch.setattr(fleet_section, "_backlog_counts", lambda: _async(None))
    html = _nav(_FakeBot(), monkeypatch, tokens=["aaa", "bbb"])
    _assert_balanced(html)  # send-safety: no unbalanced tag can crash the edit
    assert "2/2" in html
    assert "✅" in html
    # collapsed roster blockquote with the per-token lines
    assert html.count("<blockquote expandable>") == 1
    assert "@aaa" in html and "@bbb" in html


def test_roster_bad_token_degrades_to_unreachable_line(monkeypatch):
    # One good token, one revoked → "1/2 reachable" (⚠️), the bad one is a ❌ line, panel NOT blanked.
    def _factory(tok):
        return _FakeProbeBot(username=tok) if tok == "good" else _FakeProbeBot(boom="me")

    monkeypatch.setattr(fleet_section, "_probe_bot", _factory)
    monkeypatch.setattr(fleet_section, "_backlog_counts", lambda: _async(None))
    html = _nav(_FakeBot(), monkeypatch, tokens=["good", "bad"])
    assert "1/2" in html
    assert "@good" in html  # the reachable token still renders
    assert "🛰" in html or "⚠" in html  # headline present


def test_roster_no_tokens_shows_none_headline(monkeypatch):
    monkeypatch.setattr(fleet_section, "_backlog_counts", lambda: _async(None))
    html = _nav(_FakeBot(), monkeypatch, tokens=[])
    # headline degrades to the "no tokens" line; no roster blockquote
    assert "<blockquote expandable>" not in html


def test_roster_webhook_probe_degrades_without_downgrading_reachability(monkeypatch):
    # get_me succeeds but get_webhook_info raises → token is still ✅ reachable, webhook shows "unknown".
    monkeypatch.setattr(fleet_section, "_probe_bot", lambda tok: _FakeProbeBot(boom="webhook"))
    monkeypatch.setattr(fleet_section, "_backlog_counts", lambda: _async(None))
    html = _nav(_FakeBot(), monkeypatch, tokens=["aaa"])
    assert "1/1" in html  # reachable despite the webhook probe failing


def test_probe_closes_session_even_on_error(monkeypatch):
    # The throwaway probe Bot's session must be closed (no leak) whether the probe succeeds or raises.
    fake = _FakeProbeBot(boom="both")
    monkeypatch.setattr(fleet_section, "_probe_bot", lambda tok: fake)
    result = asyncio.run(fleet_section._probe_token("x"))
    assert result["reachable"] is False
    assert fake.session.closed is True


# ─────────────────────────────── #19 backlog line + drain action ───────────────────────────────


def test_backlog_line_shows_status_counts(monkeypatch):
    monkeypatch.setattr(fleet_section, "_probe_bot", lambda tok: _FakeProbeBot())
    monkeypatch.setattr(fleet_section, "_backlog_counts", lambda: _async({"pending": 3, "done": 10}))
    html = _nav(_FakeBot(), monkeypatch, tokens=["aaa"])
    assert "pending 3" in html and "done 10" in html


def test_backlog_line_unavailable_degrades(monkeypatch):
    monkeypatch.setattr(fleet_section, "_probe_bot", lambda tok: _FakeProbeBot())
    monkeypatch.setattr(fleet_section, "_backlog_counts", lambda: _async(None))
    html = _nav(_FakeBot(), monkeypatch, tokens=["aaa"])
    assert "📥" in html  # the backlog line is present even when the probe degrades


def test_drain_prompt_shows_confirm_button(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(fleet_section, "_probe_bot", lambda tok: _FakeProbeBot())
    monkeypatch.setattr(fleet_section, "_backlog_counts", lambda: _async(None))
    _set_tokens(monkeypatch, ["aaa"])
    cb = _FakeCallback(777, _FakeBot(), data=fleet_section._CB_DRAIN)
    asyncio.run(fleet_section.drain_prompt(cb))
    flat = [b for row in cb.message.edits[-1]["reply_markup"].inline_keyboard for b in row]
    assert any(b.callback_data == fleet_section._CB_DRAIN_CONFIRM for b in flat)


def test_drain_confirm_runs_drainer_and_audits(monkeypatch, caplog):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(fleet_section, "_probe_bot", lambda tok: _FakeProbeBot())
    monkeypatch.setattr(fleet_section, "_backlog_counts", lambda: _async(None))
    _set_tokens(monkeypatch, ["aaa"])

    ran = {}

    async def _fake_drain():
        ran["called"] = True
        return {"processed": 5, "failed": 1}

    import app.modules.notifications.infrastructure.jobs as nj

    monkeypatch.setattr(nj, "drain_notification_jobs", _fake_drain)

    cb = _FakeCallback(777, _FakeBot(), data=fleet_section._CB_DRAIN_CONFIRM)
    with caplog.at_level("INFO", logger="tezkino.tgbot.admin"):
        asyncio.run(fleet_section.drain_confirm(cb))
    assert ran.get("called") is True
    assert cb.message.edits  # re-rendered
    audit = [r for r in caplog.records if "fleet_drain" in r.getMessage()]
    assert audit and "processed=5" in audit[0].getMessage() and "failed=1" in audit[0].getMessage()


def test_drain_confirm_error_degrades_to_toast(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(fleet_section, "_probe_bot", lambda tok: _FakeProbeBot())
    monkeypatch.setattr(fleet_section, "_backlog_counts", lambda: _async(None))
    _set_tokens(monkeypatch, ["aaa"])

    async def _boom():
        raise RuntimeError("drainer exploded")

    import app.modules.notifications.infrastructure.jobs as nj

    monkeypatch.setattr(nj, "drain_notification_jobs", _boom)
    cb = _FakeCallback(777, _FakeBot(), data=fleet_section._CB_DRAIN_CONFIRM)
    asyncio.run(fleet_section.drain_confirm(cb))  # must NOT raise
    assert cb.answers  # toasted


def test_drain_confirm_fail_closed_for_non_admin(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: False)

    async def _boom():
        raise AssertionError("drainer must not run for a non-admin")

    import app.modules.notifications.infrastructure.jobs as nj

    monkeypatch.setattr(nj, "drain_notification_jobs", _boom)
    cb = _FakeCallback(555, _FakeBot(), data=fleet_section._CB_DRAIN_CONFIRM)
    asyncio.run(fleet_section.drain_confirm(cb))
    assert cb.message.edits == []
    assert cb.answers and "🚫" in (cb.answers[0]["text"] or "")


# ─────────────────────────────── #20 refresh-all action ───────────────────────────────


def test_refresh_all_prompt_shows_confirm_button(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(fleet_section, "_probe_bot", lambda tok: _FakeProbeBot())
    monkeypatch.setattr(fleet_section, "_backlog_counts", lambda: _async(None))
    _set_tokens(monkeypatch, ["aaa"])
    cb = _FakeCallback(777, _FakeBot(), data=fleet_section._CB_REFRESH_ALL)
    asyncio.run(fleet_section.refresh_all_prompt(cb))
    flat = [b for row in cb.message.edits[-1]["reply_markup"].inline_keyboard for b in row]
    assert any(b.callback_data == fleet_section._CB_REFRESH_ALL_CONFIRM for b in flat)


def test_refresh_all_fans_out_over_every_token(monkeypatch, caplog):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(panel.settings, "web_base_url", "https://library.example")
    monkeypatch.setattr(fleet_section, "_probe_bot", lambda tok: _FakeProbeBot())
    monkeypatch.setattr(fleet_section, "_backlog_counts", lambda: _async(None))
    _set_tokens(monkeypatch, ["aaa", "bbb"])

    made: list[Any] = []

    def _factory(tok):
        b = _FakeRefreshBot()
        made.append(b)
        return b

    monkeypatch.setattr(fleet_section, "_refresh_bot", _factory)
    cb = _FakeCallback(777, _FakeBot(), data=fleet_section._CB_REFRESH_ALL_CONFIRM)
    with caplog.at_level("INFO", logger="tezkino.tgbot.admin"):
        asyncio.run(fleet_section.refresh_all_confirm(cb))
    # both tokens got commands + menu writes, and their sessions were closed
    assert len(made) == 2
    assert all(b.set_commands_calls and b.set_menu_calls for b in made)
    assert all(b.session.closed for b in made)
    audit = [r for r in caplog.records if "fleet_refresh_all" in r.getMessage()]
    assert audit and "ok=2" in audit[0].getMessage() and "total=2" in audit[0].getMessage()


def test_refresh_all_failed_helper_degrades_without_aborting(monkeypatch, caplog):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(panel.settings, "web_base_url", "https://library.example")
    monkeypatch.setattr(fleet_section, "_probe_bot", lambda tok: _FakeProbeBot())
    monkeypatch.setattr(fleet_section, "_backlog_counts", lambda: _async(None))
    _set_tokens(monkeypatch, ["good", "bad"])

    def _factory(tok):
        return _FakeRefreshBot(boom=(tok == "bad"))

    monkeypatch.setattr(fleet_section, "_refresh_bot", _factory)
    cb = _FakeCallback(777, _FakeBot(), data=fleet_section._CB_REFRESH_ALL_CONFIRM)
    with caplog.at_level("INFO", logger="tezkino.tgbot.admin"):
        asyncio.run(fleet_section.refresh_all_confirm(cb))  # must not raise
    audit = [r for r in caplog.records if "fleet_refresh_all" in r.getMessage()]
    assert audit and "ok=1" in audit[0].getMessage() and "total=2" in audit[0].getMessage()
    assert cb.answers and cb.answers[0].get("show_alert") is True  # a helper failed → alert


def test_refresh_all_fail_closed_for_non_admin(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: False)

    def _factory(tok):
        raise AssertionError("no refresh Bot may be built for a non-admin")

    monkeypatch.setattr(fleet_section, "_refresh_bot", _factory)
    cb = _FakeCallback(555, _FakeBot(), data=fleet_section._CB_REFRESH_ALL_CONFIRM)
    asyncio.run(fleet_section.refresh_all_confirm(cb))
    assert cb.message.edits == []
    assert cb.answers and "🚫" in (cb.answers[0]["text"] or "")


# ─────────────────────────────── helpers ───────────────────────────────


def _async(value):
    """Wrap a value in an awaitable so a monkeypatched probe can be ``lambda: _async(...)``."""

    async def _coro():
        return value

    return _coro()
