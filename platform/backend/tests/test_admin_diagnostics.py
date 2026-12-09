"""Diagnostics section (id="diagnostics", 🩺) — the call-plane observability cluster.

Verifies, against fakes (no live bot/MTProto), that the section:

* registers with the reserved id/icon/order and renders through the shell's ``getme_navigate`` (balanced markup);
* rolls the 🩺 verdict correctly — ❌ when the MTProto pool is degraded, ❌ when a webhook is set (hijack flag),
  ⚠️ on config drift, ✅ when the call plane is clean;
* surfaces every real probe (#1 pool, #2 breakers, #3 gate resolve, #4 storage admin-rights, #5 dual store,
  #6 config drift, #7 webhook deep-read) and DEGRADES gracefully when an internal is missing/raises;
* the 🔁 force-reprobe action is fail-closed (a demoted admin's tap does nothing), audit-logged, and re-renders.

The section's ``getme.diagnostics.*`` keys are not yet merged into the ``.po`` (the integrate phase wires them), so
``t`` degrades an unknown key to its trailing SLUG segment. These tests therefore assert on the STABLE surfaces
that survive slug-degradation: emoji verdicts (🩺/✅/❌/⚠️), the raw expandable blockquote's ``code`` field names +
values, interpolated data (channel id, webhook url), and the slug segments themselves — never the uz copy.
"""

import asyncio
from typing import TYPE_CHECKING, Any
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiogram.types import MenuButtonCommands, MenuButtonWebApp, Message, WebAppInfo

from app.presentation.bot import i18n
from app.presentation.bot.admin import panel
from app.presentation.bot.admin.panel import _CB_NAV_PREFIX, getme_navigate
from app.presentation.bot.admin.sections import SECTIONS
from app.presentation.bot.admin.sections import diagnostics as diag
from app.presentation.bot.markup import md_to_html

_BALANCE_TAGS = "b|i|code|blockquote|tg-emoji"


def _frag(key: str) -> str:
    """The longest ``{placeholder}``- and markup-free literal run of ``key``'s resolved copy — a wording-stable
    render assert (the keys are merged into the `.po`, so the render substitutes params; we match the invariant part).
    """
    resolved = i18n.t(key)
    cleaned = [re.sub(r"[`*]", "", p).strip() for p in re.split(r"\{[^}]*\}", resolved)]
    return max(cleaned, key=len)


def _assert_balanced(html: str) -> None:
    stack: list[str] = []
    for m in re.finditer(rf"</?({_BALANCE_TAGS})(?:\s[^>]*)?>", html):
        tag = m.group(1)
        if m.group(0).startswith("</"):
            assert stack and stack[-1] == tag, f"unbalanced </{tag}> in {html!r}"
            stack.pop()
        else:
            stack.append(tag)
    assert not stack, f"unclosed {stack} in {html!r}"


class _FakeBot:
    """aiogram-Bot stand-in for the shared gather the shell runs before a section renders."""

    def __init__(self, *, webhook_url="", commands=None, menu="webapp"):
        self._webhook_url = webhook_url
        self._commands = commands if commands is not None else [SimpleNamespace(command=f"c{i}") for i in range(8)]
        self._menu = menu

    async def get_me(self):
        return SimpleNamespace(
            id=8763361632,
            username="tezkinotopbot",
            first_name="TezKino Top",
            can_join_groups=True,
            can_read_all_group_messages=True,
            supports_inline_queries=True,
            can_connect_to_business=True,
            has_main_web_app=False,
        )

    async def get_my_commands(self, *, scope=None, language_code=None):
        return list(self._commands)

    async def get_chat_menu_button(self, *, chat_id=None):
        if self._menu == "webapp" and chat_id is not None:
            return MenuButtonWebApp(text="Library", web_app=WebAppInfo(url="https://library.example"))
        return MenuButtonCommands()

    async def get_webhook_info(self):
        return SimpleNamespace(
            url=self._webhook_url,
            pending_update_count=3,
            ip_address="1.2.3.4" if self._webhook_url else None,
            max_connections=40 if self._webhook_url else None,
            last_error_date=None,
            last_error_message=None,
        )

    async def get_my_star_balance(self):
        return SimpleNamespace(amount=7, nanostar_amount=0)


class _FakeCallbackMessage(Message):
    if TYPE_CHECKING:  # declared for mypy only; the runtime attribute is set with object.__setattr__ (frozen model)
        edits: list[dict[str, Any]]

    def __init__(self, _bot):
        # pydantic validates these kwargs exactly as Message.model_validate would (int date, dict chat)
        fields: dict[str, Any] = {"message_id": 1, "date": 0, "chat": {"id": 1, "type": "private"}}
        super().__init__(**fields)
        object.__setattr__(self, "edits", [])

    def edit_text(self, text: str | None = None, *args: Any, **kwargs: Any) -> Any:
        # sync method returning the awaitable: aiogram's stub is sync too (it returns an EditMessageText method)
        return self._record_edit(text, **kwargs)

    async def _record_edit(self, text: str | None, **kwargs: Any) -> bool:
        self.edits.append({"text": text, **kwargs})
        return True


class _FakeCallback:
    def __init__(self, user_id, bot, *, data=""):
        self.from_user = SimpleNamespace(id=user_id)
        self.bot = bot
        self.message = _FakeCallbackMessage(bot)
        self.data = data
        self.answers: list[dict[str, Any]] = []

    async def answer(self, text=None, **kwargs):
        self.answers.append({"text": text, **kwargs})


# ─────────────────────────────── shared stubs for the module-level probes ───────────────────────────────


@pytest.fixture(autouse=True)
def _stub_probes(monkeypatch):
    """Neutralize the real telegram/DB internals so tests are deterministic and offline.

    Defaults model a HEALTHY call plane (pool ok, storage reachable, bot is channel owner, both stores ok, gate
    resolves). Each test overrides only what it needs.
    """
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)

    # Pre-wiring, this section's keys are not yet in the .po. The SHELL looks up ``getme.sec.diagnostics.title``
    # via the REAL ``i18n.t`` (not the section's slug-safe wrapper), so seed the section's authored keys into
    # ``_REFERENCE_KEYS`` — that makes ``t`` degrade an untranslated key to its SLUG placeholder (the documented
    # policy) instead of raising, exactly as the integrate phase will once it merges _i18n/diagnostics.json.
    _i18n_json = Path(diag.__file__).parent / "_i18n" / "diagnostics.json"
    seeded = frozenset(json.loads(_i18n_json.read_text(encoding="utf-8")))
    monkeypatch.setattr(i18n, "_REFERENCE_KEYS", i18n._REFERENCE_KEYS | seeded)

    def _status():
        return {
            "status": "ok",
            "pool_clients": 1,
            "pool_connected": True,
            "storage_channel": "ok",
            "token_configured": True,
        }

    monkeypatch.setattr("app.infrastructure.telegram.telegram_status", _status, raising=False)

    class _Priv:
        can_delete_messages = True
        can_post_messages = True

    class _Member:
        status = SimpleNamespace(value="owner")
        privileges = _Priv()

    class _Client:
        is_connected = True

        async def get_chat_member(self, *_a, **_k):
            return _Member()

    monkeypatch.setattr("app.infrastructure.telegram.tg_client", _Client(), raising=False)

    async def _ready():
        return True, {"database": "ok", "core_store": "ok", "telegram": {}}

    monkeypatch.setattr("app.infrastructure.observability.check_readiness", _ready, raising=False)
    monkeypatch.setattr(diag.settings, "entitlement_channel_id", -100999, raising=False)


def _render(bot):
    cb = _FakeCallback(777, bot, data=f"{_CB_NAV_PREFIX}diagnostics")
    asyncio.run(getme_navigate(cb))
    edit = cb.message.edits[-1]
    return md_to_html(edit["text"]), edit


# ─────────────────────────────── registration ───────────────────────────────


def test_section_registered_with_reserved_slot():
    s = SECTIONS["diagnostics"]
    assert s.icon == "🩺" and s.order == 30 and s.title_key == "getme.sec.diagnostics.title"
    assert s.keyboard is not None  # owns a force-reprobe action


# ─────────────────────────────── render + verdict ───────────────────────────────


def test_render_healthy_verdict_and_balanced():
    html, _ = _render(_FakeBot())
    _assert_balanced(html)
    assert "🩺" in html and "✅" in html  # healthy roll-up
    # the raw expandable blockquote carries the technical field names
    assert "<blockquote expandable>" in html
    assert "pool" in html and "entitlement_gate" in html and "storage_admin" in html and "stores" in html


def test_degraded_pool_forces_error_verdict(monkeypatch):
    monkeypatch.setattr(
        "app.infrastructure.telegram.telegram_status",
        lambda: {
            "status": "degraded",
            "pool_clients": 1,
            "pool_connected": False,
            "storage_channel": "error",
            "token_configured": True,
        },
        raising=False,
    )
    html, _ = _render(_FakeBot())
    assert _frag("getme.diagnostics.verdict_error") in html and "🩺" in html  # degraded — closes the "all green" lie
    assert "status=degraded" in html  # the raw pool detail spells out why


def test_webhook_set_is_hijack_flagged():
    html, _ = _render(_FakeBot(webhook_url="https://evil.example/hook"))
    assert _frag("getme.diagnostics.verdict_error") in html  # a set webhook forces the ❌ verdict
    assert "🔒" in html and "evil.example" in html  # red-flagged hijack line


def test_config_drift_triggers_warn_verdict(monkeypatch):
    monkeypatch.setattr(diag.settings, "web_base_url", "http://insecure.example", raising=False)
    # menu NOT web_app + only 1 command → drift; pool ok + no webhook → ⚠️ (not ❌)
    html, _ = _render(_FakeBot(menu="commands", commands=[SimpleNamespace(command="start")]))
    assert "⚠" in html  # drift verdict/marker
    assert "drift.commands" in html and "1/8" in html  # the raw drift detail


def test_storage_admin_missing_rights(monkeypatch):
    class _Priv:
        can_delete_messages = False
        can_post_messages = True

    class _Member:
        status = SimpleNamespace(value="administrator")
        privileges = _Priv()

    class _Client:
        is_connected = True

        async def get_chat_member(self, *_a, **_k):
            return _Member()

    monkeypatch.setattr("app.infrastructure.telegram.tg_client", _Client(), raising=False)
    html, _ = _render(_FakeBot())
    assert "delete=False" in html and "status=degraded" in html  # rights gap surfaced in raw detail


def test_entitlement_gate_unset_is_read_only(monkeypatch):
    monkeypatch.setattr(diag.settings, "entitlement_channel_id", 0, raising=False)
    html, _ = _render(_FakeBot())
    assert "configured=False" in html  # #3 shows unset without any gate mutation


# ─────────────────────────────── graceful degradation ───────────────────────────────


def test_probes_degrade_when_internals_raise(monkeypatch):
    def _boom(*_a, **_k):
        raise RuntimeError("telegram gone")

    monkeypatch.setattr("app.infrastructure.telegram.telegram_status", _boom, raising=False)

    class _DeadClient:
        is_connected = True

        async def get_chat_member(self, *_a, **_k):
            raise RuntimeError("rpc down")

    monkeypatch.setattr("app.infrastructure.telegram.tg_client", _DeadClient(), raising=False)

    async def _ready_boom():
        raise RuntimeError("db gone")

    monkeypatch.setattr("app.infrastructure.observability.check_readiness", _ready_boom, raising=False)

    # Must NOT raise and must still render a degraded panel, never blank.
    html, _ = _render(_FakeBot())
    _assert_balanced(html)
    assert "🩺" in html
    assert "status=unknown" in html  # pool degraded to unknown instead of crashing
    assert "resolve=error" in html  # gate probe degraded


# ─────────────────────────────── force-reprobe action ───────────────────────────────


def test_reprobe_fail_closed(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: False)
    cb = _FakeCallback(555, _FakeBot(), data=diag._CB_REPROBE)
    asyncio.run(diag.reprobe(cb))
    assert cb.answers and cb.answers[0].get("show_alert") is True  # denied
    assert not cb.message.edits  # a demoted admin's tap does nothing


def test_reprobe_runs_probe_audits_and_rerenders(monkeypatch, caplog):
    calls = {"force": None}

    async def _probe(*, force=False):
        calls["force"] = force
        return "ok"

    monkeypatch.setattr("app.infrastructure.telegram.probe_storage_channel", _probe, raising=False)
    cb = _FakeCallback(777, _FakeBot(), data=diag._CB_REPROBE)
    with caplog.at_level("INFO"):
        asyncio.run(diag.reprobe(cb))
    assert calls["force"] is True  # bypassed the TTL
    assert cb.message.edits  # re-rendered in place
    assert any("getme audit" in r.message and "reprobe" in r.message for r in caplog.records)


def test_reprobe_degrades_when_probe_missing(monkeypatch, caplog):
    def _boom(*, force=False):
        raise RuntimeError("no probe")

    monkeypatch.setattr("app.infrastructure.telegram.probe_storage_channel", _boom, raising=False)
    cb = _FakeCallback(777, _FakeBot(), data=diag._CB_REPROBE)
    with caplog.at_level("INFO"):
        asyncio.run(diag.reprobe(cb))  # must not raise
    assert any("reprobe" in r.message and "storage=error" in r.message for r in caplog.records)
    assert cb.message.edits
