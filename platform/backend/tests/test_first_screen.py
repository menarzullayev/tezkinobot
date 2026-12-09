"""The first screen after ADR-023 (#1/#11/#13/#14/#20).

ADR-022 gave `/start` three segments. ADR-023 re-decided what the screen is FOR, and these pin the parts of
that decision a reader cannot infer from the copy:

  * the cinema is the FIRST thing pressable (#1/#13) — the reel viewer's whole reason for arriving;
  * the viewer is greeted by name (#11);
  * a persistent menu is installed, once (#14);
  * headline figures are REAL or absent, never zero (#20) — the project already shipped one metric that
    silently meant something else, and "0 films" on the screen whose argument IS the catalogue is worse than
    no figure at all;
  * pressing a menu button does not fall into the search catch-all — the failure mode there is a menu that
    looks broken while every component works exactly as written.
"""

import asyncio

import pytest

from app.presentation.bot import i18n, stats
from app.presentation.bot import onboarding as onboarding_mod
from app.presentation.bot.admin import panel as panel_mod

PLAIN_ID = 555
ADMIN_ID = 1808327630


@pytest.fixture(autouse=True)
def _clean_stats():
    stats.reset_cache()
    yield
    stats.reset_cache()


@pytest.fixture
def no_db(monkeypatch):
    """Stub the two DB-backed edges of the screen: the library token and the headline probes."""
    from aiogram.types import InlineKeyboardButton

    async def _lib(telegram_id, text="lib"):
        return InlineKeyboardButton(text=text, url="https://library.example/auth?token=x")

    monkeypatch.setattr(onboarding_mod, "web_entry_button", _lib)
    monkeypatch.setattr(panel_mod.settings, "bot_admin_ids_str", "")

    async def _headline(**k):
        return stats.Headline(titles=9277, viewers=1234)

    monkeypatch.setattr(stats, "headline", _headline)


def _build(user_id=PLAIN_ID, *, is_new=True, name="Saidakbar"):
    async def _run():
        token = i18n.set_locale("uz")
        try:
            return await onboarding_mod.build(user_id, is_new=is_new, name=name)
        finally:
            i18n.reset_locale(token)

    return asyncio.run(_run())


def _buttons(markup):
    return [b for row in markup.inline_keyboard for b in row]


# ─────────────────────────────── #1 / #13 action first ───────────────────────────────


def test_cinema_is_the_first_pressable_thing(no_db):
    _, markup = _build()
    first = _buttons(markup)[0]
    assert "Kinoteatr" in first.text, "the cinema is not the primary CTA — the reel viewer's reason for coming"
    assert getattr(first, "web_app", None) is not None, "the cinema should open as a Mini App over HTTPS"


def test_library_is_demoted_below_the_cinema(no_db):
    _, markup = _build()
    labels = [b.text for b in _buttons(markup)]
    assert any("Kinoteatr" in x for x in labels)
    assert labels.index(next(x for x in labels if "Kinoteatr" in x)) == 0


# ─────────────────────────────── #11 greeting ───────────────────────────────


def test_viewer_is_greeted_by_name(no_db):
    text, _ = _build(name="Saidakbar")
    assert "Saidakbar" in text


def test_missing_name_degrades_to_a_plain_greeting(no_db):
    text, _ = _build(name=None)
    assert text.strip(), "a nameless viewer got an empty screen"
    assert "None" not in text, "a missing name leaked into the copy"


# ─────────────────────────────── #20 honest figures ───────────────────────────────


def test_catalogue_size_is_shown(no_db):
    text, _ = _build()
    assert "9 277" in text or "9277" in text, "the catalogue size — the one figure we genuinely lead on — is missing"


def test_failed_probe_renders_nothing_not_zero(monkeypatch, no_db):
    """THE guard on #20. 'real' was the PO's word; a broken probe must not print '0 films'."""

    async def _dead(**k):
        return stats.Headline(titles=None, viewers=None)

    monkeypatch.setattr(stats, "headline", _dead)
    text, _ = _build()
    assert "0" not in text.split("\n")[0], "a failed probe printed a zero headline"
    assert text.strip(), "a failed probe blanked the whole screen"


def test_headline_cache_keeps_the_last_good_value(monkeypatch):
    """A transient DB blip must not blank a number that was correct 30 seconds ago."""
    calls = {"n": 0}

    async def _titles():
        calls["n"] += 1
        return 9277 if calls["n"] == 1 else None

    async def _viewers():
        return 5

    monkeypatch.setattr(stats, "_count_published_titles", _titles)
    monkeypatch.setattr(stats, "_count_viewers", _viewers)

    first = asyncio.run(stats.headline(force=True))
    second = asyncio.run(stats.headline(force=True))
    assert first.titles == 9277
    assert second.titles == 9277, "one failed probe threw away a known-good figure"


# ─────────────────────────────── #14 persistent menu ───────────────────────────────


def test_menu_has_cinema_search_and_help():
    token = i18n.set_locale("uz")
    try:
        kb = onboarding_mod.menu_keyboard()
    finally:
        i18n.reset_locale(token)

    labels = [b.text for row in kb.keyboard for b in row]
    assert any("Kinoteatr" in x for x in labels)
    assert any("Qidirish" in x for x in labels)
    assert kb.is_persistent, "the menu would vanish, defeating the point of a persistent bar"


def test_menu_stays_small():
    """Every row costs screen space on EVERY message, forever."""
    token = i18n.set_locale("uz")
    try:
        kb = onboarding_mod.menu_keyboard()
    finally:
        i18n.reset_locale(token)
    assert len(kb.keyboard) <= 2, "the persistent menu is growing into a wall"


def test_menu_labels_are_routed_before_search():
    """THE trap: a reply-keyboard press sends its LABEL as text.

    Without a handler ahead of the catch-all, tapping "🔍 Qidirish" searches for the word "Qidirish" — the
    menu looks broken while every component behaves exactly as written.
    """
    from app.presentation.bot import discovery

    order = [h.callback.__name__ for h in discovery.router.message.handlers]
    assert order.index("on_menu_search") < order.index("on_plain_text")
    assert order.index("on_menu_help") < order.index("on_plain_text")


def test_menu_labels_resolve_in_every_locale():
    """The label is matched against the viewer's OWN locale, so a missing translation breaks their menu."""
    from app.presentation.bot import discovery

    for key in ("menu.search", "menu.help"):
        labels = discovery._labels(key)
        assert len(labels) >= len(i18n.SUPPORTED_LOCALES), f"{key} is not translated in every locale"
        assert all(x.strip() for x in labels)


# ─────────────────────────────── segments still work ───────────────────────────────


def test_returning_viewer_gets_a_shorter_screen(no_db):
    cold, _ = _build(is_new=True)
    warm, _ = _build(is_new=False)
    assert len(warm) < len(cold), "the returning screen repeats the full onboarding"


def test_admin_row_only_for_admins(monkeypatch, no_db):
    """Compared against the rendered label rather than a hardcoded word — these screens are Uzbek."""
    token = i18n.set_locale("uz")
    try:
        console_label = i18n.t("btn.admin_console")
    finally:
        i18n.reset_locale(token)

    monkeypatch.setattr(panel_mod.settings, "bot_admin_ids_str", str(ADMIN_ID))
    _, admin_kb = _build(ADMIN_ID, is_new=False)
    assert any(b.text == console_label for b in _buttons(admin_kb))

    _, plain_kb = _build(PLAIN_ID, is_new=False)
    assert not any(b.text == console_label for b in _buttons(plain_kb)), "admin row leaked to a non-admin"
