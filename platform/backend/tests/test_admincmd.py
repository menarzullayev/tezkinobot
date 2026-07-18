"""Admin /getme command — fail-closed gating + live self-introspection report.

The handler reads the live aiogram ``Bot`` (get_me/get_my_commands/get_chat_menu_button); here those are faked so
the pure gate + formatting logic is tested without a live bot.
"""

import asyncio
from types import SimpleNamespace

from app.tgbot import admincmd
from app.tgbot.admincmd import getme_command, is_bot_admin


class _FakeBot:
    """Minimal aiogram-Bot stand-in exposing the three introspection calls /getme makes."""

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

    async def get_my_commands(self):
        return [SimpleNamespace(command="start"), SimpleNamespace(command="help")]

    async def get_chat_menu_button(self, **_kwargs):
        return SimpleNamespace(type="commands")


class _FakeMessage:
    def __init__(self, user_id: int):
        self.from_user = SimpleNamespace(id=user_id)
        self.bot = _FakeBot()
        self.replies: list[str] = []

    async def answer(self, text, **_kwargs):
        self.replies.append(text)


def test_is_bot_admin_fail_closed(monkeypatch):
    # Empty admin list ⇒ nobody is an admin (fail-closed), mirroring the admin_token API gate.
    monkeypatch.setattr(admincmd.settings, "bot_admin_ids_str", "")
    assert is_bot_admin(777) is False
    monkeypatch.setattr(admincmd.settings, "bot_admin_ids_str", "777, 888")
    assert is_bot_admin(777) is True
    assert is_bot_admin(999) is False


def test_getme_denies_non_admin(monkeypatch):
    monkeypatch.setattr(admincmd, "is_bot_admin", lambda tid: False)
    msg = _FakeMessage(555)
    asyncio.run(getme_command(msg))
    assert len(msg.replies) == 1
    # localized deny — the report title must NOT appear (no capability leak to a non-admin)
    assert "getMe" not in msg.replies[0]
    assert "🚫" in msg.replies[0]


def test_getme_admin_shows_capabilities(monkeypatch):
    monkeypatch.setattr(admincmd, "is_bot_admin", lambda tid: True)
    msg = _FakeMessage(777)
    asyncio.run(getme_command(msg))
    assert len(msg.replies) == 1
    report = msg.replies[0]
    # identity + every capability flag + counts appear (raw API field names, ✅/❌ from the live values)
    assert "@tezkinotopbot" in report and "8763361632" in report
    assert "✅ `can_join_groups`" in report
    assert "❌ `has_main_web_app`" in report  # the one False flag
    assert "can_read_all_group_messages" in report
    assert "2" in report  # 2 commands
    assert "commands" in report  # menu-button type
