"""Admin console — the SECURITY section (id="security"): deploy safety & trust boundary (features #14–#17).

The section answers "is this deploy production-safe?" from inside Telegram. These tests drive it through the same
fakes the shell tests use (``test_admincmd.py``): navigate via ``getme:nav:security`` and assert on the rendered
HTML, plus unit-test the pure posture/sentinel/rights helpers. The load-bearing invariants:

* LEAKLESS — the render NEVER contains a secret VALUE, only ✅/⚠️/❌ verdicts, counts and field names;
* the headline verdict rolls up correctly (❌ missing > ⚠️ placeholder/footgun > ✅ safe);
* every probe degrades gracefully (the default-rights Bot-API call failing → "unavailable", never a crash);
* the fail-closed admin gate on nav (a demoted admin's stale keyboard renders nothing);
* the markup-balance invariant holds (a broken tag crashes the real send).
"""

import asyncio
import pytest
from typing import TYPE_CHECKING, Any
import re
from types import SimpleNamespace

from app.presentation.bot.admin import panel
from app.presentation.bot.admin.panel import _CB_NAV_PREFIX, getme_navigate
from app.presentation.bot.admin.sections import SECTIONS
from app.presentation.bot.admin.sections import security as security_section
from app.presentation.bot.i18n import t as _real_t
from app.presentation.bot.markup import md_to_html

_BALANCE_TAGS = "b|i|code|blockquote|tg-emoji"


def _frag(key: str) -> str:
    """The longest ``{placeholder}``- and markup-free literal run of ``key``'s resolved copy — a wording-stable
    assert. The section's keys are merged into the `messages.ftl`, so ``_t_slug`` in the section resolves real copy (not the
    msgid); the invariant literal segment is what the render reproduces regardless of interpolated values.
    """
    resolved = _real_t(key)
    cleaned = [re.sub(r"[`*]", "", p).strip() for p in re.split(r"\{[^}]*\}", resolved)]
    return max(cleaned, key=len)


def _t_slug(key, /, **params):
    """Slug-fallback ``t`` for the SHELL's title/back-button lookups in a nav-through test.

    The shell renders the section header via ``t(section.title_key)`` directly (not the section's own slug-safe
    wrapper); ``getme.sec.security.title`` lands in the ``messages.ftl`` only at the INTEGRATE phase. Patching the shell's
    ``t`` to degrade an unknown key to its slug mirrors that eventual state so this slice's nav tests are green
    without editing the ``messages.ftl`` (which this parallel build must not touch)."""
    try:
        return _real_t(key, **params)
    except KeyError:
        return key


def _patch_shell_i18n(monkeypatch):
    """Make the shell's ``t`` slug-tolerant for the duration of a nav-through test (see :func:`_t_slug`)."""
    monkeypatch.setattr(panel, "t", _t_slug)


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
    """Bot stand-in. The security section's only live call is the default-admin-rights probe; the rest of these
    methods satisfy the SHELL's shared ``_gather`` (get_me / commands / menu / webhook / stars / db) so a nav-through
    test reaches the section via ``getme_navigate``."""

    def __init__(self, *, rights="none", rights_raises=False):
        # rights: "none" → no default rights; a ChatAdministratorRights-like object → those fields; None → server None.
        self._rights = rights
        self._rights_raises = rights_raises

    async def get_my_default_administrator_rights(self):
        if self._rights_raises:
            raise RuntimeError("rights probe down")
        if self._rights == "none":
            return SimpleNamespace(**dict.fromkeys(security_section._RIGHT_FIELDS, False))
        return self._rights

    # ── shell gather probes (so getme_navigate can re-render the section) ──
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
        return [SimpleNamespace(command="start")]

    async def get_chat_menu_button(self, *, chat_id=None):
        from aiogram.types import MenuButtonCommands

        return MenuButtonCommands()

    async def get_webhook_info(self):
        return SimpleNamespace(url="", pending_update_count=0)

    async def get_my_star_balance(self):
        return SimpleNamespace(amount=0, nanostar_amount=0)


class _FakeCallbackMessage:
    def __init__(self):
        self.edits: list[dict[str, Any]] = []

    def edit_text(self, text: str | None = None, *args: Any, **kwargs: Any) -> Any:
        # sync method returning the awaitable: aiogram's stub is sync too (it returns an EditMessageText method)
        return self._record_edit(text, **kwargs)

    async def _record_edit(self, text: str | None, **kwargs: Any) -> bool:
        self.edits.append({"text": text, **kwargs})
        return True


class _FakeCallback:
    def __init__(self, user_id: int, bot: _FakeBot, *, data: str = "") -> None:
        self.from_user = SimpleNamespace(id=user_id)
        self.bot = bot
        self.message = _FakeCallbackMessage()
        self.data = data
        self.answers: list[dict[str, Any]] = []

    async def answer(self, text=None, **kwargs):
        self.answers.append({"text": text, **kwargs})


# A real aiogram Message subclass so the shell's ``isinstance(callback.message, Message)`` crash-guard passes when we
# navigate through ``getme_navigate`` (which re-renders via the shell's ``render_section_edit`` → ``_edit_in_place``).
from aiogram.types import Message
from app.presentation.bot.admin.sections.base import PanelContext
from typing import cast


def _panel_ctx(**kw: Any) -> PanelContext:
    """A duck-typed PanelContext: the sections read only the attributes the test sets."""
    return cast(PanelContext, SimpleNamespace(**kw))  # the fake carries the attributes the section reads


class _RealCallbackMessage(Message):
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


class _NavCallback:
    """A callback whose ``.message`` is a real Message (so the shell crash-guard clears) for nav-through tests."""

    def __init__(self, user_id: int, bot: _FakeBot, *, data: str = "") -> None:
        self.from_user = SimpleNamespace(id=user_id)
        self.bot = bot
        self.message = _RealCallbackMessage()
        self.data = data
        self.answers: list[dict[str, Any]] = []

    async def answer(self, text=None, **kwargs):
        self.answers.append({"text": text, **kwargs})


# ─────────────────────────────── registry ───────────────────────────────


def test_security_section_registered_at_order_50():
    assert "security" in SECTIONS
    sec = SECTIONS["security"]
    assert sec.icon == "🛡" and sec.order == 50
    assert sec.title_key == "getme.sec.security.title"


# ─────────────────────────────── nav render (fail-closed + full body) ───────────────────────────────


# The five settings the security headline is computed from (`security_section._secret_postures`). Any test
# asserting a headline must pin ALL of them: leaving one to the ambient .env is what made this file pass in CI
# and fail on every configured machine, while never exercising the configured branch at all.
_SECRET_FIELDS = ("jwt_secret", "stream_signing_secret", "admin_token", "telegram_api_id", "telegram_api_hash")


def _pin_secrets(monkeypatch: pytest.MonkeyPatch, *, configured: bool) -> None:
    values = {
        "jwt_secret": "a-real-jwt-secret-not-the-repo-default",
        "stream_signing_secret": "a-real-signing-secret",
        "admin_token": "a-real-admin-token",
        "telegram_api_id": 1234567,
        "telegram_api_hash": "a-real-api-hash",
    }
    empty = {"telegram_api_id": 0}
    for field in _SECRET_FIELDS:
        monkeypatch.setattr(security_section.settings, field, values[field] if configured else empty.get(field, ""))


def test_nav_to_security_renders_and_is_balanced(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    _patch_shell_i18n(monkeypatch)
    monkeypatch.setattr(security_section.settings, "bot_use_custom_emoji", False)  # plain glyphs for stable asserts
    _pin_secrets(monkeypatch, configured=False)  # assert the MISSING verdict against a KNOWN empty config
    cb = _NavCallback(777, _FakeBot(), data=f"{_CB_NAV_PREFIX}security")
    asyncio.run(getme_navigate(cb))
    assert len(cb.message.edits) == 1
    html = md_to_html(cb.message.edits[-1]["text"])
    _assert_balanced(html)
    # the four features render (keys are merged into the messages.ftl; assert the resolved localized copy):
    assert _frag("getme.security.secrets_title") in html  # #14 secret board
    assert _frag("getme.security.gate_title") in html  # #16 admin gate
    assert _frag("getme.security.headline_bad") in html  # #14 verdict (fake settings → a missing secret)
    # ONE collapsed technical blockquote (the heavy detail)
    assert html.count("<blockquote expandable>") == 1 and html.count("</blockquote>") == 1
    # raw secret field names live in the technical detail (leakless — the NAME, never the value)
    assert "<code>JWT_SECRET</code>" in html


def test_nav_to_security_fail_closed_for_non_admin(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: False)
    cb = _NavCallback(555, _FakeBot(), data=f"{_CB_NAV_PREFIX}security")
    asyncio.run(getme_navigate(cb))
    assert cb.message.edits == []  # no render for a demoted / non-admin
    assert cb.answers and "🚫" in (cb.answers[0]["text"] or "")


# ─────────────────────────────── LEAKLESS invariant ───────────────────────────────


def test_render_never_leaks_a_secret_value(monkeypatch):
    # Seed real-looking secret values; the render must contain NONE of them (booleans/verdicts/names only).
    monkeypatch.setattr(security_section.settings, "jwt_secret", "super-secret-jwt-abc123")
    monkeypatch.setattr(security_section.settings, "stream_signing_secret", "stream-sign-xyz789")
    monkeypatch.setattr(security_section.settings, "admin_token", "admin-tok-qqq")
    monkeypatch.setattr(security_section.settings, "telegram_api_hash", "deadbeefhash")
    monkeypatch.setattr(security_section.settings, "bot_use_custom_emoji", False)
    ctx = _panel_ctx(bot=_FakeBot(), admin_id=777)
    body = asyncio.run(security_section.render(ctx))
    for secret in ("super-secret-jwt-abc123", "stream-sign-xyz789", "admin-tok-qqq", "deadbeefhash"):
        assert secret not in body, f"secret value {secret!r} leaked into the render"


# ─────────────────────────────── #14 secret-presence postures ───────────────────────────────


def test_jwt_posture_placeholder_missing_present(monkeypatch):
    monkeypatch.setattr(security_section.settings, "jwt_secret", "")
    assert security_section._jwt_posture() == security_section._MISSING
    monkeypatch.setattr(security_section.settings, "jwt_secret", "change-me-in-production")
    assert security_section._jwt_posture() == security_section._PLACEHOLDER
    monkeypatch.setattr(security_section.settings, "jwt_secret", "a-strong-secret")
    assert security_section._jwt_posture() == security_section._PRESENT


def test_int_and_str_postures(monkeypatch):
    assert security_section._int_posture(0) == security_section._MISSING
    assert security_section._int_posture(12345) == security_section._PRESENT
    assert security_section._str_posture("") == security_section._MISSING
    assert security_section._str_posture("x") == security_section._PRESENT


# ─────────────────────────────── headline verdict roll-up ───────────────────────────────


def test_headline_bad_when_a_secret_missing():
    postures = [("k", security_section._PRESENT), ("k", security_section._MISSING)]
    assert _frag("getme.security.headline_bad") in security_section._headline(postures, [])


def test_headline_warn_when_placeholder_or_sentinel():
    placeholder = [("k", security_section._PRESENT), ("k", security_section._PLACEHOLDER)]
    assert _frag("getme.security.headline_warn") in security_section._headline(placeholder, [])
    allgood = [("k", security_section._PRESENT)]
    assert _frag("getme.security.headline_warn") in security_section._headline(allgood, ["⚠️ a footgun"])


def test_headline_ok_when_all_present_and_clean():
    postures = [("k", security_section._PRESENT), ("k", security_section._PRESENT)]
    assert _frag("getme.security.headline_ok") in security_section._headline(postures, [])


# ─────────────────────────────── #15 config sentinels (prod-gated) ───────────────────────────────


def test_sentinels_prod_gated_jwt_and_admin_token(monkeypatch):
    monkeypatch.setattr(security_section.settings, "environment", "production")
    monkeypatch.setattr(security_section.settings, "jwt_secret", "change-me-in-production")
    monkeypatch.setattr(security_section.settings, "admin_token", "")
    monkeypatch.setattr(security_section.settings, "stream_signing_secret", "signing-ok")
    monkeypatch.setattr(security_section.settings, "web_base_url", "https://ok.example")
    lines = security_section._sentinels()
    joined = "\n".join(lines)
    assert _frag("getme.security.sentinel.jwt_prod") in joined
    assert _frag("getme.security.sentinel.admin_token_prod") in joined
    assert _frag("getme.security.sentinel.signing_empty") not in joined  # signing is set → no warning
    assert _frag("getme.security.sentinel.web_not_https") not in joined  # https → no warning


def test_sentinels_not_prod_skips_prod_gated(monkeypatch):
    # A dev deploy with a placeholder JWT + empty admin token must NOT raise the prod-gated footguns.
    monkeypatch.setattr(security_section.settings, "environment", "development")
    monkeypatch.setattr(security_section.settings, "jwt_secret", "change-me-in-production")
    monkeypatch.setattr(security_section.settings, "admin_token", "")
    monkeypatch.setattr(security_section.settings, "stream_signing_secret", "signing-ok")
    monkeypatch.setattr(security_section.settings, "web_base_url", "https://ok.example")
    joined = "\n".join(security_section._sentinels())
    assert _frag("getme.security.sentinel.jwt_prod") not in joined
    assert _frag("getme.security.sentinel.admin_token_prod") not in joined


def test_sentinel_web_not_https_fires_in_any_env(monkeypatch):
    monkeypatch.setattr(security_section.settings, "environment", "development")
    monkeypatch.setattr(security_section.settings, "stream_signing_secret", "ok")
    monkeypatch.setattr(security_section.settings, "web_base_url", "http://insecure.example")
    assert any(_frag("getme.security.sentinel.web_not_https") in ln for ln in security_section._sentinels())


# ─────────────────────────────── #16 admin trust boundary ───────────────────────────────


def test_admin_boundary_gate_open_when_no_admins(monkeypatch):
    monkeypatch.setattr(security_section.settings, "bot_admin_ids_str", "")
    monkeypatch.setattr(security_section.settings, "telegram_helper_bot_tokens_str", "")
    monkeypatch.setattr(security_section.settings, "bot_use_custom_emoji", False)
    lines = security_section._admin_boundary(777)
    joined = "\n".join(lines)
    assert _frag("getme.security.gate_open") in joined  # ⚠️ closed to everyone


def test_admin_boundary_count_and_acting_admin_and_helpers(monkeypatch):
    monkeypatch.setattr(security_section.settings, "bot_admin_ids_str", "777, 888")
    monkeypatch.setattr(security_section.settings, "telegram_helper_bot_tokens_str", "tokA, tokB")
    monkeypatch.setattr(security_section.settings, "bot_use_custom_emoji", False)
    joined = "\n".join(security_section._admin_boundary(777))
    assert _frag("getme.security.gate_count") in joined  # N admins
    # acting-admin highlight line present (the admin_id is interpolated into the resolved copy)
    assert _frag("getme.security.gate_you") in joined
    assert _frag("getme.security.helper_tokens") in joined  # helper-token count line
    # helper tokens are COUNTED, never printed
    assert "tokA" not in joined and "tokB" not in joined


# ─────────────────────────────── #17 default administrator rights (probe) ───────────────────────────────


def test_default_rights_probe_none_when_no_rights():
    probed = asyncio.run(security_section._default_rights(_FakeBot(rights="none")))
    assert probed is not None
    status, granted = probed
    assert status == "none" and granted == []


def test_default_rights_probe_lists_granted():
    rights = SimpleNamespace(**dict.fromkeys(security_section._RIGHT_FIELDS, False))
    object.__setattr__(rights, "can_delete_messages", True)
    object.__setattr__(rights, "can_invite_users", True)
    probed = asyncio.run(security_section._default_rights(_FakeBot(rights=rights)))
    assert probed is not None
    status, granted = probed
    assert status == "set"
    assert "can_delete_messages" in granted and "can_invite_users" in granted


def test_default_rights_probe_degrades_on_error():
    # A failing Bot-API probe → None, so the section renders "unavailable" and never crashes the panel.
    assert asyncio.run(security_section._default_rights(_FakeBot(rights_raises=True))) is None


def test_rights_block_unavailable_when_probe_none():
    lines = security_section._rights_block(None)
    assert any(_frag("getme.security.rights_unavailable") in ln for ln in lines)


def test_rights_block_warns_on_broad_right(monkeypatch):
    monkeypatch.setattr(security_section.settings, "bot_use_custom_emoji", False)
    lines = security_section._rights_block(("set", ["can_delete_messages"]))
    joined = "\n".join(lines)
    assert "⚠️" in joined and _frag("getme.security.rights_set") in joined


def test_rights_block_ok_on_narrow_right(monkeypatch):
    monkeypatch.setattr(security_section.settings, "bot_use_custom_emoji", False)
    lines = security_section._rights_block(("set", ["can_pin_messages"]))
    joined = "\n".join(lines)
    assert "✅" in joined  # a non-broad right is not a footgun


# ─────────────────────────────── graceful degrade end-to-end ───────────────────────────────


def test_render_degrades_when_rights_probe_fails(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    _patch_shell_i18n(monkeypatch)
    monkeypatch.setattr(security_section.settings, "bot_use_custom_emoji", False)
    cb = _NavCallback(777, _FakeBot(rights_raises=True), data=f"{_CB_NAV_PREFIX}security")
    asyncio.run(getme_navigate(cb))  # must not raise
    html = md_to_html(cb.message.edits[-1]["text"])
    _assert_balanced(html)
    # the unavailable line rendered; the panel is still whole
    assert _frag("getme.security.rights_unavailable") in html


def test_branded_emoji_when_toggle_on(monkeypatch):
    monkeypatch.setattr(security_section.settings, "bot_use_custom_emoji", True)
    ids = {"✅": "5776375003280838798", "⚠️": "5881702736843511327", "❌": "5778527486270770928"}
    monkeypatch.setattr(security_section, "resolve_emoji_id", lambda glyph: ids.get(glyph))
    ctx = _panel_ctx(bot=_FakeBot(), admin_id=777)
    body = asyncio.run(security_section.render(ctx))
    html = md_to_html(body)
    _assert_balanced(html)
    assert "<tg-emoji" in html  # at least one branded verdict glyph


def test_can_manage_chat_is_not_flagged_as_broad():
    """A warning nobody can clear is worse than no warning.

    Telegram forces `can_manage_chat` on for every administrator — setMyDefaultAdministratorRights with
    `can_manage_chat: false` comes back `true` (verified against the live Bot API, 2026-07-20). Listing it as
    a "surprisingly broad" right therefore produced a permanent ⚠️ that no operator action could resolve,
    which trains people to ignore the whole security section. The rights that stay flagged are the revocable
    ones: delete / restrict / promote / post.
    """
    assert "can_manage_chat" not in security_section._BROAD_RIGHTS
    for revocable in ("can_delete_messages", "can_restrict_members", "can_promote_members", "can_post_messages"):
        assert revocable in security_section._BROAD_RIGHTS


def test_least_privilege_default_rights_produce_no_warning():
    """The posture we actually shipped: only the Telegram-forced baseline + invite → clean panel."""
    probe = ("set", ["can_manage_chat", "can_invite_users"])
    assert security_section._rights_block(probe)[0].startswith(security_section._mark(security_section._MARK_OK))

    # A genuinely broad grant must still warn.
    broad = ("set", ["can_manage_chat", "can_promote_members"])
    assert security_section._rights_block(broad)[0].startswith(security_section._mark(security_section._MARK_WARN))


def test_security_headline_flips_when_the_secrets_are_present(monkeypatch):
    """The mirror image, which nothing covered before: a fully configured deploy must NOT read as unsafe.

    Both branches matter — the old test only ever ran the unconfigured one, so a regression in the configured
    path (the one that actually ships) would have gone unnoticed.
    """
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    _patch_shell_i18n(monkeypatch)
    monkeypatch.setattr(security_section.settings, "bot_use_custom_emoji", False)
    _pin_secrets(monkeypatch, configured=True)

    cb = _NavCallback(777, _FakeBot(), data=f"{_CB_NAV_PREFIX}security")
    asyncio.run(getme_navigate(cb))
    html = md_to_html(cb.message.edits[-1]["text"])
    _assert_balanced(html)
    assert _frag("getme.security.headline_bad") not in html, "a configured deploy is reported as missing a secret"
