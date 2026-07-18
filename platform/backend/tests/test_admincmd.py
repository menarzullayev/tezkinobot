"""Admin /getme — the interactive self-introspection PANEL (PO UI/UX upgrade, 2026-07-19).

Fail-closed gating (command + every callback) + panel formatting + the three action callbacks (refresh/setcmds/
setmenu) are tested against fakes so the pure gate/format/wire logic runs without a live bot. The live send (message
effect, real Telegram calls) is verified separately.
"""

import asyncio
import re
from types import SimpleNamespace

from app.tgbot import admincmd
from app.tgbot.admincmd import (
    _CB_REFRESH,
    _CB_SETCMDS,
    _CB_SETMENU,
    _MESSAGE_EFFECT_CELEBRATE,
    getme_command,
    getme_refresh,
    getme_set_commands,
    getme_set_menu,
    is_bot_admin,
)
from app.tgbot.markup import md_to_html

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
    """aiogram-Bot stand-in for the panel's live calls, recording the mutating ones (set_my_commands/menu)."""

    def __init__(self, *, commands=None, menu_type="commands", webhook=True, stars=7):
        self._commands = commands if commands is not None else []
        self._menu_type = menu_type
        self._webhook = webhook
        self._stars = stars
        self.set_commands_calls: list[dict] = []
        self.set_menu_calls: list[object] = []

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

    async def get_my_commands(self, **_kwargs):
        return self._commands

    async def get_chat_menu_button(self, **_kwargs):
        return SimpleNamespace(type=self._menu_type)

    async def get_webhook_info(self):
        if self._webhook:
            return SimpleNamespace(url="https://hook.example", pending_update_count=2)
        return SimpleNamespace(url="", pending_update_count=0)

    async def get_my_star_balance(self):
        if self._stars is None:
            raise RuntimeError("stars not enabled")
        return SimpleNamespace(amount=self._stars, nanostar_amount=0)

    async def set_my_commands(self, commands, **kwargs):
        self.set_commands_calls.append({"commands": commands, **kwargs})

    async def set_chat_menu_button(self, *, menu_button):
        self.set_menu_calls.append(menu_button)


class _FakeMessage:
    def __init__(self, user_id: int, bot: _FakeBot):
        self.from_user = SimpleNamespace(id=user_id)
        self.bot = bot
        self.answers: list[dict] = []

    async def answer(self, text, **kwargs):
        self.answers.append({"text": text, **kwargs})


class _FakeCallbackMessage:
    def __init__(self, bot: _FakeBot):
        self.bot = bot
        self.chat = SimpleNamespace(type="private")
        self.edits: list[dict] = []

    async def edit_text(self, text, **kwargs):
        self.edits.append({"text": text, **kwargs})


class _FakeCallback:
    def __init__(self, user_id: int, bot: _FakeBot):
        self.from_user = SimpleNamespace(id=user_id)
        self.bot = bot
        self.message = _FakeCallbackMessage(bot)
        self.data = ""
        self.answers: list[dict] = []

    async def answer(self, text=None, **kwargs):
        self.answers.append({"text": text, **kwargs})


# ─────────────────────────────── gate ───────────────────────────────


def test_is_bot_admin_fail_closed(monkeypatch):
    monkeypatch.setattr(admincmd.settings, "bot_admin_ids_str", "")
    assert is_bot_admin(777) is False
    monkeypatch.setattr(admincmd.settings, "bot_admin_ids_str", "777, 888")
    assert is_bot_admin(777) is True
    assert is_bot_admin(999) is False


def test_getme_denies_non_admin(monkeypatch):
    monkeypatch.setattr(admincmd, "is_bot_admin", lambda tid: False)
    msg = _FakeMessage(555, _FakeBot())
    asyncio.run(getme_command(msg))
    assert len(msg.answers) == 1
    # localized deny — the panel title / capabilities must NOT leak to a non-admin
    assert "🚫" in msg.answers[0]["text"]
    assert "Imkoniyatlar" not in msg.answers[0]["text"]
    assert "reply_markup" not in msg.answers[0]  # no interactive panel for a denied caller


# ─────────────────────────────── panel render (command) ───────────────────────────────


def test_getme_admin_renders_interactive_panel(monkeypatch):
    monkeypatch.setattr(admincmd, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(admincmd.settings, "bot_brand_emoji_yes", "")  # unset → plain flags
    monkeypatch.setattr(admincmd.settings, "bot_brand_emoji_no", "")
    bot = _FakeBot(commands=[], menu_type="commands")
    msg = _FakeMessage(777, bot)
    asyncio.run(getme_command(msg))

    assert len(msg.answers) == 1
    ans = msg.answers[0]
    raw = ans["text"]
    html = md_to_html(raw)
    _assert_balanced(html)

    # identity + human labels (NOT raw API names as the primary view)
    assert "@tezkinotopbot" in html and "8763361632" in html
    assert "Guruhlarga qo'shiladi" in html  # human capability line
    assert "Inline qidiruv" in html
    # collapsed technical view: the RAW flag names live inside ONE expandable blockquote
    assert html.count("<blockquote expandable>") == 1 and html.count("</blockquote>") == 1
    assert "<code>can_join_groups</code>" in html
    assert "<code>has_main_web_app</code>" in html
    # empty-commands warning surfaced (actionable gap)
    assert "Buyruq menyusi bo'sh" in html
    # health block present
    assert "Webhook" in html and "Stars" in html and "Baza" in html
    # inline keyboard present with all four buttons
    kb = ans["reply_markup"]
    flat = [b for row in kb.inline_keyboard for b in row]
    assert any(b.callback_data == _CB_REFRESH for b in flat)
    assert any(b.callback_data == _CB_SETCMDS for b in flat)
    assert any(b.callback_data == _CB_SETMENU for b in flat)
    # CopyText button: no callback, carries the bot id as copy_text (Bot API 7.11)
    copy_btn = next(b for b in flat if b.copy_text is not None)
    assert copy_btn.copy_text.text == "8763361632"
    assert copy_btn.callback_data is None
    # message effect on the INITIAL send (private chat celebratory 🎉)
    assert ans["message_effect_id"] == _MESSAGE_EFFECT_CELEBRATE


def test_panel_custom_emoji_fallback_plain_when_unset(monkeypatch):
    monkeypatch.setattr(admincmd, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(admincmd.settings, "bot_brand_emoji_yes", "")
    monkeypatch.setattr(admincmd.settings, "bot_brand_emoji_no", "")
    msg = _FakeMessage(777, _FakeBot())
    asyncio.run(getme_command(msg))
    html = md_to_html(msg.answers[0]["text"])
    assert "<tg-emoji" not in html  # no branded emoji when ids unset
    assert "✅" in html and "❌" in html  # plain flags render


def test_panel_custom_emoji_used_when_ids_set(monkeypatch):
    monkeypatch.setattr(admincmd, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(admincmd.settings, "bot_brand_emoji_yes", "5368324170671202286")
    monkeypatch.setattr(admincmd.settings, "bot_brand_emoji_no", "5368324170671202287")
    msg = _FakeMessage(777, _FakeBot())
    asyncio.run(getme_command(msg))
    html = md_to_html(msg.answers[0]["text"])
    _assert_balanced(html)
    assert '<tg-emoji emoji-id="5368324170671202286">✅</tg-emoji>' in html
    assert '<tg-emoji emoji-id="5368324170671202287">❌</tg-emoji>' in html


def test_panel_stars_unavailable_degrades(monkeypatch):
    monkeypatch.setattr(admincmd, "is_bot_admin", lambda tid: True)
    msg = _FakeMessage(777, _FakeBot(stars=None))  # get_my_star_balance raises → graceful skip
    asyncio.run(getme_command(msg))
    html = md_to_html(msg.answers[0]["text"])
    assert "mavjud emas" in html  # Stars: unavailable line, panel still rendered
    _assert_balanced(html)


# ─────────────────────────────── callbacks: admin gate (fail-closed) ───────────────────────────────


def test_refresh_callback_denied_for_non_admin(monkeypatch):
    monkeypatch.setattr(admincmd, "is_bot_admin", lambda tid: False)
    cb = _FakeCallback(555, _FakeBot())
    asyncio.run(getme_refresh(cb))
    assert cb.message.edits == []  # no action for a non-admin
    assert cb.answers and "🚫" in (cb.answers[0]["text"] or "")


def test_setcmds_callback_denied_for_non_admin(monkeypatch):
    monkeypatch.setattr(admincmd, "is_bot_admin", lambda tid: False)
    bot = _FakeBot()
    cb = _FakeCallback(555, bot)
    asyncio.run(getme_set_commands(cb))
    assert bot.set_commands_calls == []  # gate blocked the mutation
    assert cb.message.edits == []


def test_setmenu_callback_denied_for_non_admin(monkeypatch):
    monkeypatch.setattr(admincmd, "is_bot_admin", lambda tid: False)
    bot = _FakeBot()
    cb = _FakeCallback(555, bot)
    asyncio.run(getme_set_menu(cb))
    assert bot.set_menu_calls == []
    assert cb.message.edits == []


# ─────────────────────────────── callbacks: happy path ───────────────────────────────


def test_refresh_edits_panel_in_place(monkeypatch):
    monkeypatch.setattr(admincmd, "is_bot_admin", lambda tid: True)
    cb = _FakeCallback(777, _FakeBot())
    asyncio.run(getme_refresh(cb))
    assert len(cb.message.edits) == 1  # edited in place, not re-sent
    edit = cb.message.edits[0]
    _assert_balanced(md_to_html(edit["text"]))
    assert "reply_markup" in edit  # keyboard re-attached on the edit
    assert "message_effect_id" not in edit  # effects can't apply to edits
    assert cb.answers and cb.answers[0]["text"]  # a toast answers the callback


def test_refresh_handles_message_not_modified(monkeypatch):
    from aiogram.exceptions import TelegramBadRequest

    monkeypatch.setattr(admincmd, "is_bot_admin", lambda tid: True)
    cb = _FakeCallback(777, _FakeBot())

    async def _raise(*_a, **_k):
        raise TelegramBadRequest(method=SimpleNamespace(), message="Bad Request: message is not modified")

    cb.message.edit_text = _raise
    # Must NOT propagate — a no-change refresh just stops the spinner via the toast.
    asyncio.run(getme_refresh(cb))
    assert cb.answers  # still answered


def test_setcmds_registers_localized_command_set_per_language(monkeypatch):
    monkeypatch.setattr(admincmd, "is_bot_admin", lambda tid: True)
    bot = _FakeBot(commands=[])
    cb = _FakeCallback(777, bot)
    asyncio.run(getme_set_commands(cb))

    # one set_my_commands call per shipped locale, each with a language_code + private-chat scope
    langs = {c["language_code"] for c in bot.set_commands_calls}
    assert {"uz", "ru", "en", "kk"} <= langs
    for c in bot.set_commands_calls:
        assert c["scope"].__class__.__name__ == "BotCommandScopeAllPrivateChats"
        names = [bc.command for bc in c["commands"]]
        assert "start" in names and "help" in names and "web" in names  # literal command names
        # descriptions are localized (non-empty, no slug leak)
        assert all(bc.description and not bc.description.startswith("cmd.") for bc in c["commands"])
    assert cb.message.edits  # re-rendered
    assert "o'rnatildi" in cb.answers[0]["text"]  # ✅ toast


def test_setmenu_sets_webapp_when_https(monkeypatch):
    monkeypatch.setattr(admincmd, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(admincmd.settings, "web_base_url", "https://library.example")
    bot = _FakeBot()
    cb = _FakeCallback(777, bot)
    asyncio.run(getme_set_menu(cb))
    assert len(bot.set_menu_calls) == 1
    btn = bot.set_menu_calls[0]
    assert btn.__class__.__name__ == "MenuButtonWebApp"
    assert btn.web_app.url == "https://library.example"
    assert cb.message.edits  # re-rendered


def test_setmenu_falls_back_to_default_when_not_https(monkeypatch):
    monkeypatch.setattr(admincmd, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(admincmd.settings, "web_base_url", "http://insecure.example")
    bot = _FakeBot()
    cb = _FakeCallback(777, bot)
    asyncio.run(getme_set_menu(cb))
    assert bot.set_menu_calls[0].__class__.__name__ == "MenuButtonDefault"
    # the toast informs the admin an https URL is required (alert)
    assert cb.answers[0].get("show_alert") is True
