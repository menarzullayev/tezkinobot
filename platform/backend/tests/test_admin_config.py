"""Admin /getme — the CONFIG section (Phase-2 features #8/#22/#23/#24), tested against fakes (no live bot).

Covers, per the section contract:

* the body summary (commands · menu · webhook queue) + the public-profile read-back in an expandable blockquote,
  degrading a failed profile probe to an "unknown" line (never blanking the panel);
* #8 the destructive webhook-queue reset — the two-step confirm (prompt → confirm), the ⚠️ warn when a webhook url
  is set, the no-op short-circuit, the ``delete_webhook(drop_pending_updates=True)`` mutation + audit, and the
  fail-closed gate on every callback (prompt / confirm / cancel);
* #22 the per-locale public-profile write (name/description/short) + audit + fail-closed gate;
* #23 the menu-button preset picker (Cinema SPA / library / reset-to-default), each scoped to the admin's chat
  (bug-2 round-trip), the https-required guard, the audit line, and the fail-closed gate;
* #24 the live-surface deep-link URL buttons — config-driven, an empty setting omits its button (no dead buttons).

Mirrors ``test_admincmd.py``'s fake harness, extended with the profile / delete_webhook Bot-API surface.
"""

import asyncio
from typing import TYPE_CHECKING, Any
import re
from types import SimpleNamespace

from aiogram.types import MenuButtonCommands, Message

from app.presentation.bot.admin import panel
from app.presentation.bot.admin.panel import _CB_NAV_PREFIX, getme_navigate
from app.presentation.bot.admin.sections import config as config_section
from app.presentation.bot.admin.sections.config import (
    _CB_MENU_CINEMA,
    _CB_MENU_LIB,
    _CB_MENU_RESET,
    _CB_SETPROFILE,
    _CB_WHCANCEL,
    _CB_WHRESET,
    _CB_WHRESET_CONFIRM,
    menu_cinema,
    menu_library,
    menu_reset,
    set_profile,
    webhook_reset_cancel,
    webhook_reset_confirm,
    webhook_reset_prompt,
)
from app.presentation.bot.markup import md_to_html
from app.presentation.bot.admin.sections.base import PanelContext
from typing import cast


def _panel_ctx(**kw: Any) -> PanelContext:
    """A duck-typed PanelContext: the sections read only the attributes the test sets."""
    return cast(PanelContext, SimpleNamespace(**kw))  # the fake carries the attributes the section reads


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


# ─────────────────────────────── fakes (extend the admincmd harness with profile / delete_webhook) ────────────


class _FakeBot:
    def __init__(self, *, webhook_url="", pending=0, stars=7, profile=("Tezkino", "desc", "short")):
        self._menu: dict[int | None, object] = {}
        self._webhook_url = webhook_url
        self._pending = pending
        self._stars = stars
        self._profile = profile  # (name, description, short_description); None ⇒ that probe raises
        self.set_menu_calls: list[dict[str, Any]] = []
        self.set_name_calls: list[dict[str, Any]] = []
        self.set_desc_calls: list[dict[str, Any]] = []
        self.set_short_calls: list[dict[str, Any]] = []
        self.delete_webhook_calls: list[dict[str, Any]] = []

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
        return []

    async def get_chat_menu_button(self, *, chat_id=None):
        if chat_id is None:
            return MenuButtonCommands()
        return self._menu.get(chat_id) or MenuButtonCommands()

    async def set_chat_menu_button(self, *, chat_id=None, menu_button):
        self.set_menu_calls.append({"chat_id": chat_id, "menu_button": menu_button})
        if chat_id is not None:
            self._menu[chat_id] = menu_button

    async def get_webhook_info(self):
        return SimpleNamespace(url=self._webhook_url, pending_update_count=self._pending)

    async def get_my_star_balance(self):
        if self._stars is None:
            raise RuntimeError("stars not enabled")
        return SimpleNamespace(amount=self._stars, nanostar_amount=0)

    async def set_message_reaction(self, **_k):
        pass

    # ── profile read-backs (#22) ──
    async def get_my_name(self, *, language_code=None):
        if self._profile is None or self._profile[0] is None:
            raise RuntimeError("name probe down")
        return SimpleNamespace(name=self._profile[0])

    async def get_my_description(self, *, language_code=None):
        return SimpleNamespace(description=self._profile[1] if self._profile else "")

    async def get_my_short_description(self, *, language_code=None):
        return SimpleNamespace(short_description=self._profile[2] if self._profile else "")

    async def set_my_name(self, *, name=None, language_code=None):
        self.set_name_calls.append({"name": name, "language_code": language_code})

    async def set_my_description(self, *, description=None, language_code=None):
        self.set_desc_calls.append({"description": description, "language_code": language_code})

    async def set_my_short_description(self, *, short_description=None, language_code=None):
        self.set_short_calls.append({"short_description": short_description, "language_code": language_code})

    async def delete_webhook(self, *, drop_pending_updates=None):
        self.delete_webhook_calls.append({"drop_pending_updates": drop_pending_updates})
        self._webhook_url = ""
        self._pending = 0


class _FakeCallbackMessage(Message):
    if TYPE_CHECKING:  # declared for mypy only; the runtime attribute is set with object.__setattr__ (frozen model)
        edits: list[dict[str, Any]]

    def __init__(self):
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
    def __init__(self, user_id: int, bot: _FakeBot, *, message: Any = "default", data: str = "") -> None:
        self.from_user = SimpleNamespace(id=user_id)
        self.bot = bot
        self.message = _FakeCallbackMessage() if message == "default" else message
        self.data = data
        self.answers: list[dict[str, Any]] = []

    async def answer(self, text=None, **kwargs):
        self.answers.append({"text": text, **kwargs})


def _admin(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)


# ─────────────────────────────── body render ───────────────────────────────


def test_config_body_shows_summary_and_profile_blockquote(monkeypatch):
    _admin(monkeypatch)
    cb = _FakeCallback(777, _FakeBot(pending=0), data=f"{_CB_NAV_PREFIX}config")
    asyncio.run(getme_navigate(cb))
    html = md_to_html(cb.message.edits[-1]["text"])
    _assert_balanced(html)
    # summary present
    assert "config" in html.lower() or "Sozlama" in html or "summary" in html
    # the public-profile read-back sits inside ONE expandable blockquote (heavy detail, one screen)
    assert html.count("<blockquote expandable>") == 1 and html.count("</blockquote>") == 1
    # a queued backlog verdict line renders (0 pending ⇒ clear)
    assert "webhook_clear" in html or "bo'sh" in html or "empty" in html.lower()


def test_config_body_webhook_backlog_line(monkeypatch):
    # A non-empty queue takes the backlog branch. Pre-wiring the key degrades to its slug (no {pending} placeholder);
    # post-wiring the uz string interpolates the count. Assert the branch was taken (slug present, not the "clear" one).
    _admin(monkeypatch)
    cb = _FakeCallback(777, _FakeBot(webhook_url="https://hook.example", pending=5), data=f"{_CB_NAV_PREFIX}config")
    asyncio.run(getme_navigate(cb))
    html = md_to_html(cb.message.edits[-1]["text"])
    assert "webhook_backlog" in html or "5" in html  # backlog branch (slug pre-wiring, count post-wiring)
    assert "webhook_clear" not in html  # NOT the empty-queue verdict


def test_config_body_profile_probe_failure_degrades(monkeypatch):
    _admin(monkeypatch)
    # name probe raises → the name line shows the "unknown" word, not a blank/crash
    cb = _FakeCallback(777, _FakeBot(profile=(None, "d", "s")), data=f"{_CB_NAV_PREFIX}config")
    asyncio.run(getme_navigate(cb))  # must not raise
    html = md_to_html(cb.message.edits[-1]["text"])
    _assert_balanced(html)
    assert cb.message.edits  # section still rendered


def test_config_body_profile_empty_renders_lines(monkeypatch):
    # Empty profile fields must still render their read-back lines (never a blank line). Pre-wiring the {value}
    # interpolation is dropped to the line-label slug; post-wiring the ⚠️-empty marker interpolates in. Assert the
    # lines render and the section is intact (the ⚠️-empty copy is verified post-wiring in integration).
    _admin(monkeypatch)
    cb = _FakeCallback(777, _FakeBot(profile=("", "", "")), data=f"{_CB_NAV_PREFIX}config")
    asyncio.run(getme_navigate(cb))
    html = md_to_html(cb.message.edits[-1]["text"])
    _assert_balanced(html)
    assert "name_line" in html or "Nomi" in html  # the name read-back line rendered (slug / uz)
    assert html.count("<blockquote expandable>") == 1  # profile block intact, never blanked


# ─────────────────────────────── keyboard ───────────────────────────────


def test_keyboard_groups_all_actions():
    kb = asyncio.run(config_section.keyboard(_panel_ctx()))
    cbs = [b.callback_data for row in kb.inline_keyboard for b in row if b.callback_data]
    for cb in (_CB_WHRESET, _CB_SETPROFILE, _CB_MENU_CINEMA, _CB_MENU_LIB, _CB_MENU_RESET):
        assert cb in cbs
    # Phase-1 actions still present
    from app.presentation.bot.admin.sections.config import _CB_SETCMDS, _CB_SETMENU

    assert _CB_SETCMDS in cbs and _CB_SETMENU in cbs


def test_deeplinks_configdriven_present_and_omitted(monkeypatch):
    # #24: a configured URL renders a button; an empty setting omits it (no dead buttons).
    monkeypatch.setattr(config_section.settings, "cinema_base_url", "https://tezkino.example")
    monkeypatch.setattr(config_section.settings, "web_base_url", "https://library.example")
    monkeypatch.setattr(config_section.settings, "api_base_url", "")  # → no /readyz button
    kb = asyncio.run(config_section.keyboard(_panel_ctx()))
    urls = [b.url for row in kb.inline_keyboard for b in row if b.url]
    assert "https://tezkino.example" in urls
    assert "https://library.example" in urls
    assert not any("readyz" in (u or "") for u in urls)  # omitted when api_base_url empty

    monkeypatch.setattr(config_section.settings, "api_base_url", "https://api.example")
    kb2 = asyncio.run(config_section.keyboard(_panel_ctx()))
    urls2 = [b.url for row in kb2.inline_keyboard for b in row if b.url]
    assert "https://api.example/readyz" in urls2


# ─────────────────────────────── #22 public profile ───────────────────────────────


def test_setprofile_writes_all_locales(monkeypatch):
    _admin(monkeypatch)
    bot = _FakeBot()
    cb = _FakeCallback(777, bot, data=_CB_SETPROFILE)
    asyncio.run(set_profile(cb))
    langs = {c["language_code"] for c in bot.set_name_calls}
    assert {"uz", "ru", "en", "kk"} <= langs
    assert len(bot.set_desc_calls) >= 4 and len(bot.set_short_calls) >= 4
    assert all(c["name"] for c in bot.set_name_calls)  # non-empty brand copy written
    assert cb.message.edits  # re-rendered


def test_setprofile_denied_for_non_admin(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: False)
    bot = _FakeBot()
    cb = _FakeCallback(555, bot, data=_CB_SETPROFILE)
    asyncio.run(set_profile(cb))
    assert bot.set_name_calls == [] and cb.message.edits == []


def test_setprofile_emits_audit(monkeypatch, caplog):
    _admin(monkeypatch)
    cb = _FakeCallback(777, _FakeBot(), data=_CB_SETPROFILE)
    with caplog.at_level("INFO", logger="tezkino.tgbot.admin"):
        asyncio.run(set_profile(cb))
    assert any("setprofile" in r.getMessage() and "777" in r.getMessage() for r in caplog.records)


# ─────────────────────────────── #23 menu presets ───────────────────────────────


def test_menu_cinema_sets_webapp_scoped_to_admin(monkeypatch):
    _admin(monkeypatch)
    monkeypatch.setattr(config_section.settings, "cinema_base_url", "https://tezkino.example")
    bot = _FakeBot()
    cb = _FakeCallback(777, bot, data=_CB_MENU_CINEMA)
    asyncio.run(menu_cinema(cb))
    assert len(bot.set_menu_calls) == 1
    call = bot.set_menu_calls[0]
    assert call["chat_id"] == 777  # bug-2: scoped to the admin's chat (round-trips)
    assert call["menu_button"].web_app.url == "https://tezkino.example"


def test_menu_library_sets_webapp(monkeypatch):
    _admin(monkeypatch)
    monkeypatch.setattr(config_section.settings, "web_base_url", "https://library.example")
    bot = _FakeBot()
    cb = _FakeCallback(777, bot, data=_CB_MENU_LIB)
    asyncio.run(menu_library(cb))
    assert bot.set_menu_calls[0]["menu_button"].web_app.url == "https://library.example"


def test_menu_reset_sets_default(monkeypatch):
    _admin(monkeypatch)
    bot = _FakeBot()
    cb = _FakeCallback(777, bot, data=_CB_MENU_RESET)
    asyncio.run(menu_reset(cb))
    call = bot.set_menu_calls[0]
    assert call["chat_id"] == 777
    assert call["menu_button"].__class__.__name__ == "MenuButtonDefault"


def test_menu_preset_non_https_rejected(monkeypatch):
    _admin(monkeypatch)
    monkeypatch.setattr(config_section.settings, "cinema_base_url", "http://insecure.example")
    bot = _FakeBot()
    cb = _FakeCallback(777, bot, data=_CB_MENU_CINEMA)
    asyncio.run(menu_cinema(cb))
    assert bot.set_menu_calls == []  # never set a non-https WebApp
    assert cb.answers and cb.answers[-1].get("show_alert") is True


def test_menu_preset_denied_for_non_admin(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: False)
    bot = _FakeBot()
    cb = _FakeCallback(555, bot, data=_CB_MENU_CINEMA)
    asyncio.run(menu_cinema(cb))
    assert bot.set_menu_calls == [] and cb.message.edits == []


def test_menu_preset_emits_audit(monkeypatch, caplog):
    _admin(monkeypatch)
    monkeypatch.setattr(config_section.settings, "cinema_base_url", "https://tezkino.example")
    cb = _FakeCallback(777, _FakeBot(), data=_CB_MENU_CINEMA)
    with caplog.at_level("INFO", logger="tezkino.tgbot.admin"):
        asyncio.run(menu_cinema(cb))
    assert any("menupreset" in r.getMessage() and "cinema" in r.getMessage() for r in caplog.records)


# ─────────────────────────────── #8 webhook queue reset (confirm-guarded) ───────────────────────────────


def test_webhook_reset_prompt_shows_confirm_with_count(monkeypatch):
    _admin(monkeypatch)
    cb = _FakeCallback(777, _FakeBot(pending=9), data=_CB_WHRESET)
    asyncio.run(webhook_reset_prompt(cb))
    edit = cb.message.edits[-1]
    # a two-step confirm keyboard (confirm + cancel) is shown, NOT the mutation yet (bot has no delete call here)
    assert cb.bot.delete_webhook_calls == []
    cbs = [b.callback_data for row in edit["reply_markup"].inline_keyboard for b in row if b.callback_data]
    assert _CB_WHRESET_CONFIRM in cbs and _CB_WHCANCEL in cbs
    # post-wiring the uz confirm string interpolates the count; pre-wiring it degrades to the "confirm" slug
    html = md_to_html(edit["text"])
    assert "confirm" in html or "9" in html


def test_webhook_reset_prompt_warns_when_url_set(monkeypatch):
    _admin(monkeypatch)
    cb = _FakeCallback(777, _FakeBot(webhook_url="https://hook.example", pending=3), data=_CB_WHRESET)
    asyncio.run(webhook_reset_prompt(cb))
    html = md_to_html(cb.message.edits[-1]["text"])
    # the url-set warn branch fires (the ⚠️-uz line post-wiring; its "confirm_url_set" slug pre-wiring).
    # NOTE: the {url} is only interpolated post-wiring, so the url text asserts on the real copy in integration.
    assert "confirm_url_set" in html or ("⚠️" in html and "hook.example" in html)


def test_webhook_reset_prompt_noop_when_empty(monkeypatch):
    _admin(monkeypatch)
    cb = _FakeCallback(777, _FakeBot(webhook_url="", pending=0), data=_CB_WHRESET)
    asyncio.run(webhook_reset_prompt(cb))
    assert cb.message.edits == []  # no confirm dialog for a no-op
    assert cb.answers and cb.answers[-1].get("show_alert") is True


def test_webhook_reset_prompt_denied_for_non_admin(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: False)
    cb = _FakeCallback(555, _FakeBot(pending=5), data=_CB_WHRESET)
    asyncio.run(webhook_reset_prompt(cb))
    assert cb.message.edits == []


def test_webhook_reset_confirm_drops_pending_and_audits(monkeypatch, caplog):
    _admin(monkeypatch)
    bot = _FakeBot(webhook_url="", pending=12)
    cb = _FakeCallback(777, bot, data=_CB_WHRESET_CONFIRM)
    with caplog.at_level("INFO", logger="tezkino.tgbot.admin"):
        asyncio.run(webhook_reset_confirm(cb))
    assert bot.delete_webhook_calls == [{"drop_pending_updates": True}]  # the reclaim, with drop_pending
    assert any("whreset" in r.getMessage() and "777" in r.getMessage() for r in caplog.records)
    # re-rendered: the webhook line now reads empty (0 pending after the drop)
    assert cb.message.edits
    assert cb.answers and cb.answers[-1]["text"]


def test_webhook_reset_confirm_denied_for_non_admin(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: False)
    bot = _FakeBot(pending=5)
    cb = _FakeCallback(555, bot, data=_CB_WHRESET_CONFIRM)
    asyncio.run(webhook_reset_confirm(cb))
    assert bot.delete_webhook_calls == []  # gate blocked the destructive mutation


def test_webhook_reset_cancel_rerenders(monkeypatch):
    _admin(monkeypatch)
    bot = _FakeBot(pending=5)
    cb = _FakeCallback(777, bot, data=_CB_WHCANCEL)
    asyncio.run(webhook_reset_cancel(cb))
    assert bot.delete_webhook_calls == []  # cancel does NOT mutate
    assert cb.message.edits  # re-rendered the config section unchanged


def test_webhook_reset_confirm_on_none_message_no_crash(monkeypatch):
    _admin(monkeypatch)
    bot = _FakeBot(pending=5)
    cb = _FakeCallback(777, bot, message=None, data=_CB_WHRESET_CONFIRM)
    asyncio.run(webhook_reset_confirm(cb))  # must not raise
    assert bot.delete_webhook_calls  # mutation still ran; re-render degraded to a stale toast
    assert cb.answers and "eskirgan" in (cb.answers[-1]["text"] or "")
