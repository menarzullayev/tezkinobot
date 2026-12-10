"""ADR-022 — `/start` three-segment onboarding.

`start_plain` shipped with NO test coverage at all (the architecture lens flagged it as a precondition for
this change), while being the one screen every acquisition channel terminates on. These pin the properties
that made the redesign worth doing, not the wording:

  * the cinema is the PRIMARY call to action for everyone — its absence was the funnel leak;
  * a cold visitor is told about the channel gate BEFORE hitting it, so the first 403 is expected;
  * a returning visitor is not re-served the full tutorial;
  * the admin row appears only for an admin, and `is_bot_admin` stays fail-closed on an empty allow-list.
"""

import asyncio

from app.presentation.bot import i18n
from app.presentation.bot import onboarding as onboarding_mod
from app.presentation.bot.admin import panel as panel_mod

ADMIN_ID = 1808327630
PLAIN_ID = 555


def _stub_library_button(monkeypatch):
    """The File Manager button mints an auth token (DB round-trip). These tests are about SEGMENT logic, so
    the token path is stubbed — it has its own coverage in the auth tests."""
    from aiogram.types import InlineKeyboardButton

    async def _fake(telegram_id, text="lib"):
        return InlineKeyboardButton(text=text, url="https://library.example/auth?token=x")

    monkeypatch.setattr(onboarding_mod, "web_entry_button", _fake)


def _build(user_id, *, is_new):
    async def _run():
        token = i18n.set_locale("en")
        try:
            return await onboarding_mod.build(user_id, is_new=is_new)
        finally:
            i18n.reset_locale(token)

    return asyncio.run(_run())


def _button_texts(markup):
    return [b.text for row in markup.inline_keyboard for b in row]


def _cinema_targets(markup):
    """Where the cinema button actually points — WebApp url or plain url."""
    out = []
    for row in markup.inline_keyboard:
        for b in row:
            if getattr(b, "web_app", None) is not None:
                out.append(b.web_app.url)
            elif getattr(b, "url", None):
                out.append(b.url)
    return out


# ─────────────────────────────── cold visitor ───────────────────────────────


def test_cold_visitor_gets_the_cinema_and_the_gate_explained(monkeypatch):
    monkeypatch.setattr(panel_mod.settings, "bot_admin_ids_str", "")
    _stub_library_button(monkeypatch)
    text, markup = _build(PLAIN_ID, is_new=True)

    # The leak this fixes: the cinema had no button at all.
    assert any("Cinema" in b for b in _button_texts(markup)), "no cinema CTA on the cold screen"
    assert any("tezkino" in u for u in _cinema_targets(markup)), "cinema button does not point at the cinema"

    # The gate is stated up front, so the first 403 is expected rather than a wall.
    assert "join" in text.lower() or "member" in text.lower()

    # File Manager survives, but only as a secondary affordance.
    assert any("librar" in b.lower() for b in _button_texts(markup))


def test_cold_copy_names_the_actual_channel(monkeypatch):
    """The gate line must name the real channel, not a placeholder — a viewer cannot join 'the channel'."""
    monkeypatch.setattr(panel_mod.settings, "bot_admin_ids_str", "")
    _stub_library_button(monkeypatch)
    monkeypatch.setattr(onboarding_mod.settings, "entitlement_channel_url", "https://t.me/tezkinotop")
    text, _ = _build(PLAIN_ID, is_new=True)
    assert "t.me/tezkinotop" in text


# ─────────────────────────────── returning visitor ───────────────────────────────


def test_returning_visitor_is_not_re_taught(monkeypatch):
    monkeypatch.setattr(panel_mod.settings, "bot_admin_ids_str", "")
    _stub_library_button(monkeypatch)
    cold, _ = _build(PLAIN_ID, is_new=True)
    warm, markup = _build(PLAIN_ID, is_new=False)

    assert warm != cold
    assert len(warm) < len(cold), "the returning screen repeats the full onboarding"
    # …but still leads with the cinema: a returning viewer is here to watch.
    assert any("Cinema" in b for b in _button_texts(markup))


# ─────────────────────────────── admin ───────────────────────────────


def test_admin_row_only_for_admins(monkeypatch):
    monkeypatch.setattr(panel_mod.settings, "bot_admin_ids_str", str(ADMIN_ID))
    _stub_library_button(monkeypatch)

    _, admin_markup = _build(ADMIN_ID, is_new=False)
    assert any("console" in b.lower() for b in _button_texts(admin_markup))

    _, plain_markup = _build(PLAIN_ID, is_new=False)
    assert not any("console" in b.lower() for b in _button_texts(plain_markup)), "admin row leaked to a non-admin"


def test_admin_row_is_fail_closed_on_empty_allowlist(monkeypatch):
    """Empty BOT_ADMIN_IDS must deny everyone — including the id that is normally the admin."""
    monkeypatch.setattr(panel_mod.settings, "bot_admin_ids_str", "")
    _stub_library_button(monkeypatch)
    _, markup = _build(ADMIN_ID, is_new=False)
    assert not any("console" in b.lower() for b in _button_texts(markup))


# ─────────────────────────────── degradation ───────────────────────────────


def test_missing_cinema_url_degrades_instead_of_crashing(monkeypatch):
    """A misconfigured cinema URL must not take down /start — the rest of the screen still renders."""
    monkeypatch.setattr(panel_mod.settings, "bot_admin_ids_str", "")
    _stub_library_button(monkeypatch)
    monkeypatch.setattr(onboarding_mod.settings, "cinema_base_url", "")
    text, markup = _build(PLAIN_ID, is_new=True)
    assert text
    assert not any("Cinema" in b for b in _button_texts(markup))
    assert _button_texts(markup), "keyboard collapsed entirely"


def test_http_cinema_url_falls_back_to_a_plain_url_button(monkeypatch):
    """Telegram rejects a non-HTTPS WebApp URL; a dev host must degrade, not raise."""
    monkeypatch.setattr(panel_mod.settings, "bot_admin_ids_str", "")
    _stub_library_button(monkeypatch)
    monkeypatch.setattr(onboarding_mod.settings, "cinema_base_url", "http://localhost:5173")
    _, markup = _build(PLAIN_ID, is_new=True)
    cinema = next(b for row in markup.inline_keyboard for b in row if "Cinema" in b.text)
    assert getattr(cinema, "web_app", None) is None
    assert cinema.url == "http://localhost:5173"


def test_resolve_user_reports_first_contact_only_once():
    """The segment signal itself: the INSERT is the only trustworthy 'new' marker."""
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy.pool import StaticPool

    from app.modules.identity_auth.infrastructure import users as identity_users
    from app.infrastructure.database import Base

    async def _run():
        engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        original = vars(identity_users)["async_session"]
        vars(identity_users)["async_session"] = Session
        try:
            _, first = await identity_users.resolve_user(4242, "u", "U", None)
            _, second = await identity_users.resolve_user(4242, "u", "U", None)
        finally:
            vars(identity_users)["async_session"] = original
            await engine.dispose()
        return first, second

    first, second = asyncio.run(_run())
    assert first is True
    assert second is False, "a returning user was reported as a first contact"
