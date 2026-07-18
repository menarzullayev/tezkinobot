"""Unit tests for the gettext bot UI catalog (``app.tgbot.i18n``) and the human-latency helper (ADR-019).

The catalog is now gettext/`.po`: `uz` is the reference (100% filled), `ru`/`en`/`kk` are skeletons that fall back
to uz per key. These tests pin: (1) `t()` resolves a key to the uz string and interpolates params; (2) an explicit
non-uz locale with an empty msgstr falls back to uz; (3) a filled non-uz msgstr is used; (4) the `current_locale`
contextvar drives the locale for a bare `t("key")`; (5) a genuinely-unknown key raises `KeyError` while a merely
untranslated key does not; (6) `ngettext` picks the right plural form and falls back; (7) every reference template
still renders to *balanced* HTML through `md_to_html`; (8) `_human_latency` stays in its band.
"""

import re

import pytest

from app.tgbot import i18n
from app.tgbot.i18n import (
    DEFAULT_LOCALE,
    SUPPORTED_LOCALES,
    current_locale,
    ngettext,
    ordered_locales,
    reset_locale,
    set_locale,
    t,
)
from app.tgbot.interactions import _MAX_LATENCY_S, _MIN_LATENCY_S, _human_latency
from app.tgbot.markup import md_escape, md_to_html


def _assert_balanced_tags(html: str) -> None:
    """Every ``<b>``/``<i>``/``<code>`` open tag has a matching close, in order (no unclosed entity)."""
    stack: list[str] = []
    for m in re.finditer(r"</?(b|i|code)>", html):
        tag = m.group(1)
        if m.group(0).startswith("</"):
            assert stack and stack[-1] == tag, f"unbalanced </{tag}> in: {html!r}"
            stack.pop()
        else:
            stack.append(tag)
    assert not stack, f"unclosed tags {stack} in: {html!r}"


# ─────────────────────────────── discovery + defaults ───────────────────────────────


def test_default_and_supported_locales():
    assert DEFAULT_LOCALE == "uz"
    assert {"uz", "ru", "en", "kk"} <= SUPPORTED_LOCALES  # auto-discovered from the locales dir
    assert ordered_locales()[0] == "uz"  # default first for the /language menu
    assert set(ordered_locales()) == set(SUPPORTED_LOCALES)


# ─────────────────────────────── t() lookup + interpolation (uz reference) ───────────────────────────────


def test_t_returns_uzbek_string():
    assert "xush kelibsiz" in t("start.welcome")
    assert t("btn.cancel") == "❌ Bekor qilish"
    assert t("common.start_first") == "Avval /start ni bosing."


def test_t_interpolates_named_params():
    assert t("folder.created", name="Kino") == "✅ **Kino** jild yaratildi!"
    assert t("auth.restricted", uid=42).endswith("`42`")
    assert t("folder.delete_confirm_count", count=3) == (
        "\n⚠️ Bu jildda **3 ta fayl** bor.\nFayllar asosiy jildga ko'chiriladi."
    )


def test_t_interpolated_user_value_is_not_recursively_formatted():
    # A filename containing a brace must NOT be treated as a format field (str.format does not recurse).
    assert t("file.renamed", name="a{0}b") == "✅ Fayl nomi **a{0}b** ga o'zgartirildi"


def test_t_unknown_key_raises():
    with pytest.raises(KeyError):
        t("does.not.exist")


# ─────────────────────────────── fallback chain (requested → uz → key) ───────────────────────────────


def test_explicit_locale_empty_msgstr_falls_back_to_uz():
    # ru is a skeleton: these keys are untranslated → resolve to the uz text (not the key, no error).
    assert "xush kelibsiz" in t("start.welcome", locale="ru")
    assert t("btn.cancel", locale="ru") == t("btn.cancel", locale="uz")
    assert t("login.code_used", locale="en") == t("login.code_used", locale="uz")


def test_filled_translation_is_used_when_present():
    # The /language-flow keys ARE filled per-locale, so they render in the requested language.
    assert t("settings.language.changed", locale="ru") == "✅ Язык изменён"
    assert t("language.native_name", locale="ru") == "🇷🇺 Русский"
    assert t("language.native_name", locale="en") == "🇬🇧 English"
    assert t("language.native_name", locale="kk") == "🇰🇿 Қазақша"
    assert t("language.native_name", locale="uz") == "🇺🇿 O'zbek"


def test_untranslated_key_does_not_raise():
    # Known key + untranslated locale must fall back, never raise (only a NO-catalog key raises).
    assert t("logout.cancelled", locale="ru") == t("logout.cancelled", locale="uz")


def test_unknown_locale_falls_back_to_default():
    assert "xush kelibsiz" in t("start.welcome", locale="zz")  # unknown locale → uz


# ─────────────────────────────── contextvar drives the locale ───────────────────────────────


def test_contextvar_drives_locale():
    token = set_locale("ru")
    try:
        assert current_locale.get() == "ru"
        assert t("settings.language.changed") == "✅ Язык изменён"  # filled ru
        assert t("btn.cancel") == t("btn.cancel", locale="uz")  # untranslated → uz fallback
    finally:
        reset_locale(token)
    # After reset the default (uz) is active again.
    assert current_locale.get() == "uz"
    assert t("language.native_name") == "🇺🇿 O'zbek"


def test_set_locale_unknown_falls_back_to_default():
    token = set_locale("zz")
    try:
        assert current_locale.get() == DEFAULT_LOCALE
    finally:
        reset_locale(token)


# ─────────────────────────────── plural (ngettext) ───────────────────────────────


def test_ngettext_picks_the_right_form():
    assert ngettext("files.count", "files.count.other", 1) == "1 ta fayl"  # uz "one"
    assert ngettext("files.count", "files.count.other", 5) == "5 ta fayllar"  # uz "other"


def test_ngettext_falls_back_to_uz_forms():
    # ru is untranslated for the plural key → the uz forms (via fallback), selected by ru's own plural rule.
    assert ngettext("files.count", "files.count.other", 5, locale="ru") == "5 ta fayllar"
    assert ngettext("files.count", "files.count.other", 1, locale="ru") == "1 ta fayl"


def test_ngettext_unknown_key_raises():
    with pytest.raises(KeyError):
        ngettext("no.such.plural", "no.such.plural.n", 2)


# ─────────────────────────────── copy stays markup-safe ───────────────────────────────


@pytest.mark.parametrize("template", i18n.reference_templates())
def test_every_reference_template_renders_balanced_html(template):
    # Run each raw reference template through the same send-boundary converter the bot uses. Placeholders like
    # ``{name}`` carry no markers, so an unformatted template is a valid balanced-tag check on the copy.
    _assert_balanced_tags(md_to_html(template))


def test_hostile_filename_stays_balanced_through_a_catalog_template():
    # The real interpolation path: md_escape the user value, format into the template, convert at send.
    out = md_to_html(t("file.renamed", name=md_escape("**`inject`**")))
    _assert_balanced_tags(out)
    assert out.count("<b>") == 1 and out.count("</b>") == 1  # only the author's bold survives
    assert "<code>" not in out  # the user's backticks did not open a code span


# ─────────────────────────────── human-latency band ───────────────────────────────


def test_human_latency_short_text_hits_floor():
    assert _human_latency("") == _MIN_LATENCY_S


def test_human_latency_long_text_saturates_at_ceiling():
    assert _human_latency("x" * 10_000) == _MAX_LATENCY_S


def test_human_latency_monotonic_within_band():
    short, long = _human_latency("hi"), _human_latency("a longer reply that takes more words to read")
    assert _MIN_LATENCY_S <= short <= long <= _MAX_LATENCY_S
