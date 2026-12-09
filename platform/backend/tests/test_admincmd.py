"""Admin /getme — the navigable CONSOLE (Phase 1: dashboard shell + section registry).

The console refactored the old flat panel into a dashboard (:mod:`app.presentation.bot.admin.panel`) + self-registering
sections (:mod:`app.presentation.bot.admin.sections`). Tests cover, against fakes (no live bot):

* the fail-closed gate on the command AND every callback (a demoted admin's stale keyboard does nothing);
* the DASHBOARD render — nav keyboard built from the ``SECTIONS`` registry, the rolled-up health verdict, the
  actionable warnings preserved (nothing regresses from the flat panel);
* navigation — home↔section edit-in-place, unknown-section degrade, fail-closed re-check on nav callbacks;
* the two reference sections — overview (capabilities/health/raw-flags) renders, config's setcmds/setmenu actions
  still work end-to-end (with the bug-1/bug-2 scope round-trips, the crash-guard, and the audit log);
* the shared gather perf fan-out (required trio re-raises, optional trio degrades) and the branded-emoji base.

The live send (message effect, real Telegram calls) is verified separately.
"""

import asyncio
from aiogram.methods import SendMessage
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any, NoReturn
import re
from types import SimpleNamespace

import pytest
from aiogram.types import MenuButtonCommands, Message

from app.presentation.bot.admin import panel
from app.presentation.bot.admin.panel import (
    _CB_NAV_HOME,
    _CB_NAV_PREFIX,
    _CB_REFRESH,
    _MESSAGE_EFFECT_CELEBRATE,
    getme_command,
    getme_navigate,
    getme_refresh,
    is_bot_admin,
)
from app.presentation.bot.admin.sections import SECTIONS, ordered_sections
from app.presentation.bot.admin.sections import config as config_section
from app.presentation.bot.admin.sections import overview as overview_section
from app.presentation.bot.admin.sections.config import _CB_SETCMDS, _CB_SETMENU, set_commands, set_menu
from app.presentation.bot.markup import md_to_html
from app.presentation.bot.admin.sections.base import PanelContext
from typing import cast


def _panel_ctx(**kw: Any) -> PanelContext:
    """A duck-typed PanelContext: the sections read only the attributes the test sets."""
    return cast(PanelContext, SimpleNamespace(**kw))  # the fake carries the attributes the section reads


# Tags the send-boundary converter emits — balance must hold across all of them (a broken tag crashes the send).
_BALANCE_TAGS = "b|i|code|blockquote|tg-emoji"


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
    """aiogram-Bot stand-in for the console's live calls, recording the mutating ones (set_my_commands/menu)."""

    def __init__(self, *, default_commands=None, webhook=True, stars=7):
        # Command store keyed by (scope_class_name, language_code) — models the real Bot API: a scoped write does
        # NOT populate the DEFAULT scope, so a panel that reads the wrong scope sees empty (bug 1).
        self._commands: dict[tuple[str, str | None], list[Any]] = {}
        if default_commands:
            self._commands[("None", None)] = list(default_commands)  # seed DEFAULT scope only
        # Menu store keyed by chat_id (None = global default). Models bug 2: the GLOBAL default does NOT round-trip a
        # WebApp button — get(chat_id=None) always reports the built-in ``commands`` fallback even after a set; a
        # PER-CHAT set (chat_id=<id>) DOES round-trip.
        self._menu: dict[int | None, object] = {}
        self._webhook = webhook
        self._stars = stars
        self.set_commands_calls: list[dict[str, Any]] = []
        self.set_menu_calls: list[dict[str, Any]] = []
        self.get_commands_calls: list[dict[str, Any]] = []
        self.reaction_calls: list[dict[str, Any]] = []

    @staticmethod
    def _scope_key(scope, language_code):
        return (scope.__class__.__name__ if scope is not None else "None", language_code)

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
        self.get_commands_calls.append({"scope": scope, "language_code": language_code})
        return self._commands.get(self._scope_key(scope, language_code), [])

    async def set_my_commands(self, commands, *, scope=None, language_code=None):
        self.set_commands_calls.append({"commands": commands, "scope": scope, "language_code": language_code})
        self._commands[self._scope_key(scope, language_code)] = list(commands)

    async def get_chat_menu_button(self, *, chat_id=None):
        # Global default (chat_id=None): the WebApp write never round-trips → built-in ``commands`` fallback.
        if chat_id is None:
            return MenuButtonCommands()
        button = self._menu.get(chat_id)
        if button is None:
            # No per-chat override set yet → cascades to the built-in ``commands`` fallback.
            return MenuButtonCommands()
        return button

    async def set_chat_menu_button(self, *, chat_id=None, menu_button):
        self.set_menu_calls.append({"chat_id": chat_id, "menu_button": menu_button})
        if chat_id is not None:  # only a per-chat write is observable on read (bug-2 model)
            self._menu[chat_id] = menu_button

    async def get_webhook_info(self):
        if self._webhook:
            return SimpleNamespace(url="https://hook.example", pending_update_count=2)
        return SimpleNamespace(url="", pending_update_count=0)

    async def get_my_star_balance(self):
        if self._stars is None:
            raise RuntimeError("stars not enabled")
        return SimpleNamespace(amount=self._stars, nanostar_amount=0)

    async def set_message_reaction(self, *, chat_id, message_id, reaction):
        self.reaction_calls.append({"chat_id": chat_id, "message_id": message_id, "reaction": reaction})


class _FakeMessage:
    def __init__(self, user_id: int, bot: _FakeBot):
        self.from_user = SimpleNamespace(id=user_id)
        self.bot = bot
        self.chat = SimpleNamespace(id=user_id, type="private")  # for the ack-reaction call
        self.message_id = 42
        self.answers: list[dict[str, Any]] = []

    async def answer(self, text, **kwargs):
        self.answers.append({"text": text, **kwargs})


class _FakeCallbackMessage(Message):
    """A real aiogram ``Message`` subclass so ``isinstance(callback.message, Message)`` passes (the crash guard
    rejects an ``InaccessibleMessage`` / ``None`` — a genuine accessible message must clear it).

    ``Message`` is a frozen pydantic model with ``extra='allow'``, so the recording ``edits`` list is attached via
    ``object.__setattr__``. ``edit_text`` is overridden to record instead of hitting Telegram.
    """

    if TYPE_CHECKING:  # declared for mypy only; the runtime attribute is set with object.__setattr__ (frozen model)
        edits: list[dict[str, Any]]

    def __init__(self, _bot: _FakeBot):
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


class _InaccessibleCallbackMessage:
    """Stand-in for aiogram's ``InaccessibleMessage`` (a panel older than 48h): NOT a ``Message`` and has no
    ``edit_text`` — the crash the guard must catch. ``.chat`` is present so the router's chat filter fits."""

    def __init__(self):
        self.chat = SimpleNamespace(type="private")


class _FakeCallback:
    def __init__(self, user_id: int, bot: _FakeBot, *, message: Any = "default", data: str = "") -> None:
        self.from_user = SimpleNamespace(id=user_id)
        self.bot = bot
        # ``message="default"`` → a real accessible Message; None → an absent message; or an explicit stand-in.
        self.message = _FakeCallbackMessage(bot) if message == "default" else message
        self.data = data
        self.answers: list[dict[str, Any]] = []

    async def answer(self, text=None, **kwargs):
        self.answers.append({"text": text, **kwargs})


# ─────────────────────────────── gate ───────────────────────────────


def test_is_bot_admin_fail_closed(monkeypatch):
    monkeypatch.setattr(panel.settings, "bot_admin_ids_str", "")
    assert is_bot_admin(777) is False
    monkeypatch.setattr(panel.settings, "bot_admin_ids_str", "777, 888")
    assert is_bot_admin(777) is True
    assert is_bot_admin(999) is False


def test_getme_denies_non_admin(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: False)
    msg = _FakeMessage(555, _FakeBot())
    asyncio.run(getme_command(msg))
    assert len(msg.answers) == 1
    # localized deny — the dashboard / any section must NOT leak to a non-admin
    assert "🚫" in msg.answers[0]["text"]
    assert "Imkoniyatlar" not in msg.answers[0]["text"]
    assert "reply_markup" not in msg.answers[0]  # no interactive panel for a denied caller


# ─────────────────────────────── DASHBOARD render (command) ───────────────────────────────


@pytest.fixture(autouse=True)
def _call_plane_healthy(monkeypatch):
    """Pin the MTProto call-plane probe instead of inheriting it from the developer's .env.

    `panel.health_verdict` folds `telegram.telegram_status()` into the dashboard verdict so the panel can
    never claim "healthy" while play/forward are dead. That probe reads REAL process state: with a bot token
    configured but no pool connected — i.e. every test run on a configured machine — it reports "degraded",
    and the verdict became a call-plane warning no matter what the test set up.

    That is why these tests passed in CI and failed locally: CI has no .env, so the probe returned a
    different answer. A test whose result depends on whether the developer configured their machine is not
    testing the thing it names. Individual tests override this to assert the degraded path.
    """
    import app.infrastructure.telegram as telegram_mod

    monkeypatch.setattr(telegram_mod, "telegram_status", lambda: {"status": "ok"})


def test_getme_admin_renders_dashboard(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    bot = _FakeBot()  # no commands registered, global-default menu → both warnings show
    msg = _FakeMessage(777, bot)
    asyncio.run(getme_command(msg))

    assert len(msg.answers) == 1
    ans = msg.answers[0]
    html = md_to_html(ans["text"])
    _assert_balanced(html)

    # dashboard header + identity + copyable id
    assert "Bot boshqaruv paneli" in html
    assert "@tezkinotopbot" in html and "8763361632" in html
    # rolled-up health verdict on the dashboard (detail lives in a section) — ⚠️ because two warnings
    assert "Holat:" in html
    # the actionable warnings are preserved on the dashboard (nothing regresses)
    assert "Buyruq menyusi bo'sh" in html
    # message effect on the INITIAL send (private chat celebratory 🎉)
    assert ans["message_effect_id"] == _MESSAGE_EFFECT_CELEBRATE


def test_dashboard_nav_keyboard_built_from_registry(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    bot = _FakeBot()
    msg = _FakeMessage(777, bot)
    asyncio.run(getme_command(msg))
    kb = msg.answers[0]["reply_markup"]
    flat = [b for row in kb.inline_keyboard for b in row]

    # one nav button per registered section, callback getme:nav:<id>, ordered by Section.order
    nav = [b for b in flat if b.callback_data and b.callback_data.startswith(_CB_NAV_PREFIX)]
    nav_ids = [b.callback_data.removeprefix(_CB_NAV_PREFIX) for b in nav]
    assert nav_ids == [s.id for s in ordered_sections()]  # dynamic, order-driven
    assert "overview" in nav_ids and "config" in nav_ids
    # the section title is localized on the button (not the raw i18n key)
    overview_btn = next(b for b in nav if b.callback_data.endswith(":overview"))
    assert "Umumiy" in overview_btn.text
    # refresh + copy-id row present
    assert any(b.callback_data == _CB_REFRESH for b in flat)
    copy_btn = next(b for b in flat if b.copy_text is not None)
    assert copy_btn.copy_text.text == "8763361632" and copy_btn.callback_data is None


def test_dashboard_health_verdict_ok_when_no_warnings(monkeypatch):
    # A bot with commands registered (default scope) + a web_app menu → no warnings, DB ok → ✅ healthy verdict.
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    bot = _FakeBot(default_commands=[SimpleNamespace(command="start")])
    # give it a web_app menu so the menu warning also clears
    from aiogram.types import MenuButtonWebApp, WebAppInfo

    bot._menu[777] = MenuButtonWebApp(text="x", web_app=WebAppInfo(url="https://x.example"))
    msg = _FakeMessage(777, bot)
    asyncio.run(getme_command(msg))
    html = md_to_html(msg.answers[0]["text"])
    assert "sog'lom" in html  # ✅ healthy roll-up
    assert "ogohlantirish" not in html  # no warning count


def test_dashboard_health_verdict_error_when_db_down(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)

    async def _db_down():
        return False

    monkeypatch.setattr(panel, "_db_ok", _db_down)
    msg = _FakeMessage(777, _FakeBot())
    asyncio.run(getme_command(msg))
    html = md_to_html(msg.answers[0]["text"])
    assert "nosoz" in html  # ❌ unhealthy roll-up (DB is the hard dependency)


def test_dashboard_health_verdict_flags_degraded_call_plane(monkeypatch):
    # The roll-up must NOT claim "healthy" while the MTProto call-plane is degraded (play/forward/entitlement dead) —
    # the "panel lies green" trap. telegram_status()=="degraded" → the call-plane verdict, not "sog'lom".
    import app.infrastructure.telegram as tg

    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(tg, "telegram_status", lambda: {"status": "degraded"})
    msg = _FakeMessage(777, _FakeBot())
    asyncio.run(getme_command(msg))
    html = md_to_html(msg.answers[0]["text"])
    assert "Chaqiruv tekisligi" in html and "sog'lom" not in html


# ─────────────────────────────── navigation callbacks ───────────────────────────────


def test_nav_to_section_edits_in_place(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    cb = _FakeCallback(777, _FakeBot(), data=f"{_CB_NAV_PREFIX}overview")
    asyncio.run(getme_navigate(cb))
    assert len(cb.message.edits) == 1  # edited in place, not re-sent
    edit = cb.message.edits[0]
    html = md_to_html(edit["text"])
    _assert_balanced(html)
    # overview sub-panel content
    assert "Imkoniyatlar" in html and "Webhook" in html
    # the ⬅️ back button is appended by the shell (→ home)
    flat = [b for row in edit["reply_markup"].inline_keyboard for b in row]
    assert any(b.callback_data == _CB_NAV_HOME for b in flat)
    assert "message_effect_id" not in edit  # effects can't apply to edits
    assert cb.answers  # callback answered (spinner stops)


def test_nav_home_returns_to_dashboard(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    cb = _FakeCallback(777, _FakeBot(), data=_CB_NAV_HOME)
    asyncio.run(getme_navigate(cb))
    html = md_to_html(cb.message.edits[-1]["text"])
    assert "Bot boshqaruv paneli" in html  # back on the dashboard
    # the dashboard nav grid is back (not the section's back button)
    flat = [b for row in cb.message.edits[-1]["reply_markup"].inline_keyboard for b in row]
    assert any((b.callback_data or "").endswith(":overview") for b in flat)


def test_nav_unknown_section_toasts_stale_no_crash(monkeypatch):
    # A nav button for a section that no longer exists (keyboard cached pre-removal) → stale toast, no crash.
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    cb = _FakeCallback(777, _FakeBot(), data=f"{_CB_NAV_PREFIX}ghost")
    asyncio.run(getme_navigate(cb))  # must not raise
    assert cb.message.edits == []  # nothing rendered
    assert cb.answers and "eskirgan" in cb.answers[0]["text"]


def test_nav_callback_fail_closed_for_non_admin(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: False)
    cb = _FakeCallback(555, _FakeBot(), data=f"{_CB_NAV_PREFIX}overview")
    asyncio.run(getme_navigate(cb))
    assert cb.message.edits == []  # no navigation for a demoted/non-admin
    assert cb.answers and "🚫" in (cb.answers[0]["text"] or "")


def test_refresh_callback_denied_for_non_admin(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: False)
    cb = _FakeCallback(555, _FakeBot())
    asyncio.run(getme_refresh(cb))
    assert cb.message.edits == []  # no action for a non-admin
    assert cb.answers and "🚫" in (cb.answers[0]["text"] or "")


def test_refresh_edits_dashboard_in_place(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    cb = _FakeCallback(777, _FakeBot())
    asyncio.run(getme_refresh(cb))
    assert len(cb.message.edits) == 1  # edited in place, not re-sent
    edit = cb.message.edits[0]
    _assert_balanced(md_to_html(edit["text"]))
    assert "Bot boshqaruv paneli" in md_to_html(edit["text"])  # refresh returns the dashboard
    assert "reply_markup" in edit
    assert "message_effect_id" not in edit
    assert cb.answers and cb.answers[0]["text"]  # a toast answers the callback


# ─────────────────────────────── overview section render ───────────────────────────────


def test_overview_renders_capabilities_health_and_raw_flags(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(overview_section.settings, "bot_use_custom_emoji", False)  # plain flags for a stable assert
    cb = _FakeCallback(777, _FakeBot(), data=f"{_CB_NAV_PREFIX}overview")
    asyncio.run(getme_navigate(cb))
    html = md_to_html(cb.message.edits[-1]["text"])
    _assert_balanced(html)
    # human capability lines (primary view, not raw API names)
    assert "Guruhlarga qo'shiladi" in html and "Inline qidiruv" in html
    # collapsed technical view: the RAW flag names live inside ONE expandable blockquote
    assert html.count("<blockquote expandable>") == 1 and html.count("</blockquote>") == 1
    assert "<code>can_join_groups</code>" in html and "<code>has_main_web_app</code>" in html
    # health block present
    assert "Webhook" in html and "Stars" in html and "Baza" in html


def test_overview_custom_emoji_plain_when_toggle_off(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(overview_section.settings, "bot_use_custom_emoji", False)
    cb = _FakeCallback(777, _FakeBot(), data=f"{_CB_NAV_PREFIX}overview")
    asyncio.run(getme_navigate(cb))
    html = md_to_html(cb.message.edits[-1]["text"])
    assert "<tg-emoji" not in html  # no branded emoji when disabled
    assert "✅" in html and "❌" in html  # plain flags render


def test_overview_custom_emoji_branded_from_base(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(overview_section.settings, "bot_use_custom_emoji", True)
    ids = {"✅": "5776375003280838798", "❌": "5778527486270770928"}  # TgAndroidIcons (top priority)
    monkeypatch.setattr(overview_section, "resolve_emoji_id", lambda glyph: ids.get(glyph))
    cb = _FakeCallback(777, _FakeBot(), data=f"{_CB_NAV_PREFIX}overview")
    asyncio.run(getme_navigate(cb))
    html = md_to_html(cb.message.edits[-1]["text"])
    _assert_balanced(html)
    assert '<tg-emoji emoji-id="5776375003280838798">✅</tg-emoji>' in html
    assert '<tg-emoji emoji-id="5778527486270770928">❌</tg-emoji>' in html


def test_overview_custom_emoji_plain_when_base_lacks_glyph(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(overview_section.settings, "bot_use_custom_emoji", True)
    monkeypatch.setattr(overview_section, "resolve_emoji_id", lambda glyph: None)
    cb = _FakeCallback(777, _FakeBot(), data=f"{_CB_NAV_PREFIX}overview")
    asyncio.run(getme_navigate(cb))
    html = md_to_html(cb.message.edits[-1]["text"])
    assert "<tg-emoji" not in html and "✅" in html and "❌" in html


def test_overview_stars_unavailable_degrades(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    cb = _FakeCallback(777, _FakeBot(stars=None), data=f"{_CB_NAV_PREFIX}overview")  # star balance raises → skip
    asyncio.run(getme_navigate(cb))
    html = md_to_html(cb.message.edits[-1]["text"])
    assert "mavjud emas" in html  # Stars: unavailable line, section still rendered
    _assert_balanced(html)


def test_overview_menu_label_localized_with_raw_token_in_blockquote(monkeypatch):
    # The primary "Menyu tugma" line shows the friendly uz label; the raw token stays in the technical blockquote.
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    cb = _FakeCallback(777, _FakeBot(), data=f"{_CB_NAV_PREFIX}overview")  # global-default menu → built-in commands
    asyncio.run(getme_navigate(cb))
    html = md_to_html(cb.message.edits[-1]["text"])
    _assert_balanced(html)
    assert "Buyruqlar ro'yxati" in html  # friendly localized label in the primary view
    quote = html.split("<blockquote expandable>")[1]
    assert "<code>commands</code>" in quote  # raw token in the collapsed technical blockquote


def test_overview_menu_label_unknown_token_falls_back_to_raw():
    # An unknown (future) Bot-API menu token must fall back to the raw token, never blank.
    signals = {"menu": SimpleNamespace(type="some_future_type")}
    assert overview_section._menu_label(signals) == "some_future_type"


def test_overview_has_main_web_app_false_shows_botfather_hint(monkeypatch):
    # has_main_web_app is always ❌ and unfixable from the panel; the line must carry the BotFather hint.
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    cb = _FakeCallback(777, _FakeBot(), data=f"{_CB_NAV_PREFIX}overview")  # fake's has_main_web_app=False
    asyncio.run(getme_navigate(cb))
    html = md_to_html(cb.message.edits[-1]["text"])
    assert "BotFather" in html
    web_app_line = next(ln for ln in html.split("\n") if "Asosiy Mini App" in ln)
    assert "BotFather" in web_app_line


# ─────────────────────────────── config section: action gate (fail-closed) ───────────────────────────────


def test_setcmds_callback_denied_for_non_admin(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: False)
    bot = _FakeBot()
    cb = _FakeCallback(555, bot, data=_CB_SETCMDS)
    asyncio.run(set_commands(cb))
    assert bot.set_commands_calls == []  # gate blocked the mutation
    assert cb.message.edits == []


def test_setmenu_callback_denied_for_non_admin(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: False)
    bot = _FakeBot()
    cb = _FakeCallback(555, bot, data=_CB_SETMENU)
    asyncio.run(set_menu(cb))
    assert bot.set_menu_calls == []
    assert cb.message.edits == []


def test_config_keyboard_carries_both_actions():
    kb = asyncio.run(config_section.keyboard(_panel_ctx()))
    labels = [b.callback_data for row in kb.inline_keyboard for b in row]
    assert _CB_SETCMDS in labels and _CB_SETMENU in labels


# ─────────────────────────────── config section: happy path (actions still work) ───────────────────────────────


def test_setcmds_registers_localized_command_set_per_language(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    bot = _FakeBot()
    cb = _FakeCallback(777, bot, data=_CB_SETCMDS)
    asyncio.run(set_commands(cb))

    # one set_my_commands call per shipped locale, each with a language_code + private-chat scope
    langs = {c["language_code"] for c in bot.set_commands_calls}
    assert {"uz", "ru", "en", "kk"} <= langs
    for c in bot.set_commands_calls:
        assert c["scope"].__class__.__name__ == "BotCommandScopeAllPrivateChats"
        names = [bc.command for bc in c["commands"]]
        assert "start" in names and "help" in names and "web" in names  # literal command names
        assert all(bc.description and not bc.description.startswith("cmd.") for bc in c["commands"])
    assert cb.message.edits  # re-rendered (the config sub-panel)
    assert "o'rnatildi" in cb.answers[0]["text"]  # ✅ toast


def test_setmenu_sets_webapp_scoped_to_admin_chat_when_https(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(panel.settings, "web_base_url", "https://library.example")
    bot = _FakeBot()
    cb = _FakeCallback(777, bot, data=_CB_SETMENU)
    asyncio.run(set_menu(cb))
    assert len(bot.set_menu_calls) == 1
    call = bot.set_menu_calls[0]
    # BUG 2 FIX: the SET is scoped to the acting admin's chat (not the global default) so it round-trips.
    assert call["chat_id"] == 777
    btn = call["menu_button"]
    assert btn.__class__.__name__ == "MenuButtonWebApp"
    assert btn.web_app.url == "https://library.example"
    assert cb.message.edits


def test_setmenu_falls_back_to_default_when_not_https(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(panel.settings, "web_base_url", "http://insecure.example")
    bot = _FakeBot()
    cb = _FakeCallback(777, bot, data=_CB_SETMENU)
    asyncio.run(set_menu(cb))
    call = bot.set_menu_calls[0]
    assert call["chat_id"] == 777  # still scoped to the admin's chat
    assert call["menu_button"].__class__.__name__ == "MenuButtonDefault"
    assert cb.answers[0].get("show_alert") is True  # the https-required alert


# ─────────────────────────────── BUG 1 + BUG 2 regression: self-report round-trips ───────────────────────────────


def test_setcmds_then_read_reports_correct_count_and_clears_warning(monkeypatch):
    # BUG 1: setcmds writes AllPrivateChats scope; the panel MUST read that scope, not the (empty) default. After
    # setcmds the overview count reflects the managed set and the empty-commands warning clears.
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    bot = _FakeBot()
    cb = _FakeCallback(777, bot, data=_CB_SETCMDS)
    asyncio.run(set_commands(cb))

    # the config sub-panel re-rendered; navigate to overview to read the count back
    cb2 = _FakeCallback(777, bot, data=f"{_CB_NAV_PREFIX}overview")
    asyncio.run(getme_navigate(cb2))
    html = md_to_html(cb2.message.edits[-1]["text"])
    expected = len(panel._MANAGED_COMMANDS)
    assert f"{expected} ta" in html  # effective command count a DM user sees, not "0 ta"
    assert "Buyruq menyusi bo'sh" not in html  # empty-commands warning cleared
    assert any(c["scope"].__class__.__name__ == "BotCommandScopeAllPrivateChats" for c in bot.get_commands_calls)


def test_read_falls_back_to_default_scope_when_private_scope_empty(monkeypatch):
    # A deployment that registered DEFAULT-scope commands must still report correctly: the scoped read returns empty
    # → fall back to the default scope. Read via the overview section.
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    bot = _FakeBot(default_commands=[SimpleNamespace(command="start"), SimpleNamespace(command="help")])
    cb = _FakeCallback(777, bot, data=f"{_CB_NAV_PREFIX}overview")
    asyncio.run(getme_navigate(cb))
    html = md_to_html(cb.message.edits[-1]["text"])
    assert "2 ta" in html  # fell back to the default scope's 2 commands
    assert "Buyruq menyusi bo'sh" not in html


def test_setmenu_then_read_reports_webapp_and_clears_warning(monkeypatch):
    # BUG 2: setmenu writes a WebApp button scoped to the admin's chat; the panel reads the SAME chat scope so it
    # round-trips. After setmenu the overview menu line shows web_app and the menu warning clears.
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(panel.settings, "web_base_url", "https://library.example")
    bot = _FakeBot()
    cb = _FakeCallback(777, bot, data=_CB_SETMENU)
    asyncio.run(set_menu(cb))

    cb2 = _FakeCallback(777, bot, data=f"{_CB_NAV_PREFIX}overview")
    asyncio.run(getme_navigate(cb2))
    html = md_to_html(cb2.message.edits[-1]["text"])
    assert "web_app" in html  # Menyu tugma line reflects the WebApp button (raw token in the blockquote)
    assert "Mini App emas" not in html  # menu warning cleared


# ─────────────────────────────── crash guard (stale / inaccessible message) ───────────────────────────────


def test_nav_on_none_message_toasts_stale_no_crash(monkeypatch):
    # A panel older than 48h → callback.message is None. edit_text would AttributeError; the isinstance(Message)
    # guard must convert it to a "re-run /getme" toast with NO raise.
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    cb = _FakeCallback(777, _FakeBot(), message=None, data=f"{_CB_NAV_PREFIX}overview")
    asyncio.run(getme_navigate(cb))  # must not raise
    assert cb.answers and "eskirgan" in cb.answers[0]["text"]
    assert cb.answers[0].get("show_alert") is True


def test_refresh_on_inaccessible_message_toasts_stale_no_crash(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    cb = _FakeCallback(777, _FakeBot(), message=_InaccessibleCallbackMessage())
    asyncio.run(getme_refresh(cb))  # must not raise
    assert cb.answers and "eskirgan" in cb.answers[0]["text"]


def test_setcmds_on_none_message_toasts_stale_no_crash(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    bot = _FakeBot()
    cb = _FakeCallback(777, bot, message=None, data=_CB_SETCMDS)
    asyncio.run(set_commands(cb))  # must not raise
    # The mutation still ran (commands are set) but the re-render degraded to the stale toast.
    assert bot.set_commands_calls
    assert cb.answers and "eskirgan" in cb.answers[0]["text"]
    assert not any("o'rnatildi" in (a["text"] or "") for a in cb.answers)  # no success toast on a stale panel


def test_setmenu_on_inaccessible_message_toasts_stale_no_crash(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(panel.settings, "web_base_url", "https://library.example")
    bot = _FakeBot()
    cb = _FakeCallback(777, bot, message=_InaccessibleCallbackMessage(), data=_CB_SETMENU)
    asyncio.run(set_menu(cb))  # must not raise
    assert bot.set_menu_calls  # mutation still ran
    assert cb.answers and "eskirgan" in cb.answers[0]["text"]


# ─────────────────────────────── broadened edit-error branches ───────────────────────────────


def _raise_bad_request(msg: str) -> Callable[..., Awaitable[NoReturn]]:
    from aiogram.exceptions import TelegramBadRequest

    async def _raise(*_a: Any, **_k: Any) -> NoReturn:
        raise TelegramBadRequest(method=SendMessage(chat_id=1, text="x"), message=msg)

    return _raise


def test_refresh_handles_message_not_modified(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    cb = _FakeCallback(777, _FakeBot())
    object.__setattr__(cb.message, "edit_text", _raise_bad_request("Bad Request: message is not modified"))
    asyncio.run(getme_refresh(cb))  # must NOT propagate — a no-change refresh just stops the spinner via the toast
    assert cb.answers


def test_refresh_handles_message_to_edit_not_found(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    cb = _FakeCallback(777, _FakeBot())
    object.__setattr__(cb.message, "edit_text", _raise_bad_request("Bad Request: message to edit not found"))
    asyncio.run(getme_refresh(cb))  # must not raise
    assert cb.answers and "eskirgan" in cb.answers[0]["text"]


def test_refresh_handles_message_cant_be_edited(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    cb = _FakeCallback(777, _FakeBot())
    object.__setattr__(cb.message, "edit_text", _raise_bad_request("Bad Request: message can't be edited"))
    asyncio.run(getme_refresh(cb))  # must not raise
    assert cb.answers and "eskirgan" in cb.answers[0]["text"]


def test_refresh_reraises_unknown_bad_request(monkeypatch):
    from aiogram.exceptions import TelegramBadRequest

    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    cb = _FakeCallback(777, _FakeBot())
    object.__setattr__(cb.message, "edit_text", _raise_bad_request("Bad Request: CHAT_WRITE_FORBIDDEN"))
    with pytest.raises(TelegramBadRequest):
        asyncio.run(getme_refresh(cb))


# ─────────────────────────────── perf fan-out: shared gather degrade / re-raise invariants ───────────


def test_gather_still_renders_when_optional_endpoint_raises(monkeypatch):
    # asyncio.gather(return_exceptions=True); a failing OPTIONAL endpoint (Stars) must degrade to None and STILL
    # yield a fully rendered dashboard (never blank it / fail the whole gather).
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    msg = _FakeMessage(777, _FakeBot(stars=None))  # get_my_star_balance raises inside the gather
    asyncio.run(getme_command(msg))
    html = md_to_html(msg.answers[0]["text"])
    _assert_balanced(html)
    assert "Bot boshqaruv paneli" in html  # dashboard rendered fully


def test_gather_still_renders_when_webhook_endpoint_raises(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    bot = _FakeBot()

    async def _boom():
        raise RuntimeError("webhook down")

    object.__setattr__(bot, "get_webhook_info", _boom)
    # navigate to overview so the webhook line renders (the dashboard only shows the roll-up)
    cb = _FakeCallback(777, bot, data=f"{_CB_NAV_PREFIX}overview")
    asyncio.run(getme_navigate(cb))
    html = md_to_html(cb.message.edits[-1]["text"])
    _assert_balanced(html)
    assert "noma'lum" in html  # webhook status unknown line


@pytest.mark.parametrize("failing", ["get_me", "get_my_commands", "get_chat_menu_button"])
def test_gather_reraises_when_required_endpoint_fails(monkeypatch, failing):
    # A failing REQUIRED probe must PROPAGATE, never silently degrade to a blank panel.
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    bot = _FakeBot()

    async def _boom(*a, **k):
        raise RuntimeError(f"{failing} down")

    object.__setattr__(bot, failing, _boom)
    msg = _FakeMessage(777, bot)
    with pytest.raises(RuntimeError, match="down"):
        asyncio.run(getme_command(msg))
    assert msg.answers == []  # no panel sent when a required signal is unavailable


# ─────────────────────────────── prioritized custom-emoji base (emoji_base.py) ───────────────────────


def test_emoji_base_resolves_in_priority_order():
    from app.presentation.bot.emoji_base import resolve_emoji_id

    assert resolve_emoji_id("✅") == "5776375003280838798"  # TgAndroidIcons wins (top priority)
    assert resolve_emoji_id("❌") == "5778527486270770928"
    assert resolve_emoji_id("🗄") is None  # a glyph no pack carries → None (caller renders plain)


def test_emoji_base_falls_back_to_next_pack(monkeypatch):
    import app.presentation.bot.emoji_base as eb

    eb._load.cache_clear()
    monkeypatch.setattr(
        eb,
        "_load",
        lambda: (
            ("TgAndroidIcons", "tgmacicons", "RestrictedEmoji"),
            {
                "TgAndroidIcons": {},  # top pack missing the glyph
                "tgmacicons": {"❔": "111"},  # → resolves here
                "RestrictedEmoji": {"❔": "999"},
            },
        ),
    )
    assert eb.resolve_emoji_id("❔") == "111"  # tgmacicons, not RestrictedEmoji


# ─────────────────────────────── identity guard + audit + modernity touches ───────────────────────────────


def test_identity_omits_at_mention_when_username_empty(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    bot = _FakeBot()

    async def _me():
        return SimpleNamespace(
            id=8763361632,
            username="",
            first_name="No Handle",
            can_join_groups=True,
            can_read_all_group_messages=True,
            supports_inline_queries=True,
            can_connect_to_business=True,
            has_main_web_app=False,
        )

    object.__setattr__(bot, "get_me", _me)
    msg = _FakeMessage(777, bot)
    asyncio.run(getme_command(msg))
    html = md_to_html(msg.answers[0]["text"])
    _assert_balanced(html)
    assert "@ " not in html and "@·" not in html and "@ ·" not in html  # no bare "@" mention
    assert "8763361632" in html and "No Handle" in html  # id + name still present


def test_setcmds_emits_audit_log(monkeypatch, caplog):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    cb = _FakeCallback(777, _FakeBot(), data=_CB_SETCMDS)
    with caplog.at_level("INFO", logger="tezkino.tgbot.admin"):
        asyncio.run(set_commands(cb))
    records = [r for r in caplog.records if "audit" in r.getMessage() and "setcmds" in r.getMessage()]
    assert records, "expected an audit log line for the setcmds mutation"
    msg_text = records[0].getMessage()
    assert "777" in msg_text  # acting admin's telegram_id recorded
    assert str(len(panel._MANAGED_COMMANDS)) in msg_text  # what changed


def test_setmenu_emits_audit_log(monkeypatch, caplog):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(panel.settings, "web_base_url", "https://library.example")
    cb = _FakeCallback(777, _FakeBot(), data=_CB_SETMENU)
    with caplog.at_level("INFO", logger="tezkino.tgbot.admin"):
        asyncio.run(set_menu(cb))
    records = [r for r in caplog.records if "audit" in r.getMessage() and "setmenu" in r.getMessage()]
    assert records, "expected an audit log line for the setmenu mutation"
    msg_text = records[0].getMessage()
    assert "777" in msg_text and "web_app" in msg_text  # admin + resulting menu state


def test_getme_sets_ack_reaction_on_command_message(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    bot = _FakeBot()
    msg = _FakeMessage(777, bot)
    asyncio.run(getme_command(msg))
    assert len(bot.reaction_calls) == 1
    call = bot.reaction_calls[0]
    assert call["chat_id"] == 777 and call["message_id"] == 42
    assert call["reaction"][0].emoji == panel._ACK_REACTION_EMOJI


def test_getme_ack_reaction_failure_never_breaks_command(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    bot = _FakeBot()

    async def _boom(**_k):
        raise RuntimeError("reaction not allowed")

    object.__setattr__(bot, "set_message_reaction", _boom)
    msg = _FakeMessage(777, bot)
    asyncio.run(getme_command(msg))  # must not raise
    assert len(msg.answers) == 1  # the panel still sent


def test_getme_disables_link_preview_on_initial_send(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    msg = _FakeMessage(777, _FakeBot())
    asyncio.run(getme_command(msg))
    lpo = msg.answers[0].get("link_preview_options")
    assert lpo is not None and lpo.is_disabled is True


# ─────────────────────────────── section-registry contract ───────────────────────────────


def test_section_registry_has_reference_sections():
    # overview + config are registered as the two Phase-1 reference sections proving the pattern end-to-end.
    assert "overview" in SECTIONS and "config" in SECTIONS
    assert SECTIONS["overview"].order < SECTIONS["config"].order  # order drives the nav grid


def test_duplicate_section_id_raises():
    from app.presentation.bot.admin.sections.base import Section, register

    async def _r(_ctx):
        return ""

    with pytest.raises(ValueError, match="duplicate admin section id"):
        register(Section(id="overview", icon="x", title_key="k", order=1, render=_r))


def test_backward_compat_shim_exports_router():
    # The legacy import path still resolves to the shell router (build_dispatcher / any old importer).
    from app.presentation.bot.admincmd import build_admin_routers, router

    assert router is panel.router
    assert panel.router in build_admin_routers()
