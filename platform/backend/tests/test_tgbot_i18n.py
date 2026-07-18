"""Unit tests for the gettext bot UI catalog (``app.tgbot.i18n``) and the human-latency helper (ADR-019).

The catalog is gettext/`.po`: `uz` is the complete reference and `ru`/`en`/`kk` are fully translated. There is NO
uz fallback (PO 2026-07-19): a key that is untranslated in a selected locale renders the SLUG (the key itself) as a
visible placeholder, NOT the uz text. These tests pin: (1) `t()` resolves a key to the uz string and interpolates
params; (2) each non-uz locale returns its OWN translation; (3) an untranslated key in a locale returns the slug —
never uz (exercised with a synthetic temp catalog); (4) the `current_locale` contextvar drives the locale for a
bare `t("key")`; (5) a genuinely-unknown key (in no catalog) raises `KeyError`; (6) `ngettext` picks the right
per-locale plural form; (7) every reference template still renders to *balanced* HTML through `md_to_html`;
(8) `_human_latency` stays in its band.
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


# ─────────────────────────────── synthetic-catalog fixture (slug behavior) ───────────────────────────────

# A minimal uz reference + a locale that leaves the same keys UNTRANSLATED — lets us assert the slug policy
# without depending on real copy (all shipped locales are fully translated, so the real catalog can't show a slug).
_SYNTH_UZ = (
    'msgid ""\n'
    'msgstr ""\n'
    '"Language: uz\\n"\n'
    '"Content-Type: text/plain; charset=UTF-8\\n"\n'
    '"Plural-Forms: nplurals=2; plural=(n != 1);\\n"\n\n'
    'msgid "x.only_uz"\n'
    'msgstr "Faqat uz matni"\n\n'
    'msgid "p.demo"\n'
    'msgid_plural "p.demo.other"\n'
    'msgstr[0] "{n} dona"\n'
    'msgstr[1] "{n} dona"\n'
)
_SYNTH_RU_EMPTY = (
    'msgid ""\n'
    'msgstr ""\n'
    '"Language: ru\\n"\n'
    '"Content-Type: text/plain; charset=UTF-8\\n"\n'
    '"Plural-Forms: nplurals=3; plural=(n%10==1 && n%100!=11 ? 0 : n%10>=2 && n%10<=4 && '
    '(n%100<12 || n%100>14) ? 1 : 2);\\n"\n\n'
    'msgid "x.only_uz"\n'
    'msgstr ""\n\n'
    'msgid "p.demo"\n'
    'msgid_plural "p.demo.other"\n'
    'msgstr[0] ""\n'
    'msgstr[1] ""\n'
    'msgstr[2] ""\n'
)


def _write_po(root, locale, body):
    po = root / locale / "LC_MESSAGES" / "bot.po"
    po.parent.mkdir(parents=True, exist_ok=True)
    po.write_text(body, encoding="utf-8")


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


# ─────────────────────────────── per-locale translation + slug for untranslated ───────────────────────────────


def test_each_locale_returns_its_own_translation():
    # ru/en/kk are fully translated — each returns its OWN text (not uz, not the slug). Values read from the .po.
    assert "Добро пожаловать" in t("start.welcome", locale="ru")
    assert "Welcome to Tezkino" in t("start.welcome", locale="en")
    assert t("btn.cancel", locale="ru") == "❌ Отмена"
    assert t("btn.cancel", locale="en") == "❌ Cancel"
    assert t("btn.cancel", locale="kk") == "❌ Болдырмау"
    assert t("login.code_used", locale="ru") == "⚠️ Этот код уже использован."
    assert t("logout.cancelled", locale="en") == "❌ **Sign-out cancelled.**"


def test_filled_translation_is_used_when_present():
    # The /language-flow keys render in the requested language.
    assert t("settings.language.changed", locale="ru") == "✅ Язык изменён"
    assert t("language.native_name", locale="ru") == "🇷🇺 Русский"
    assert t("language.native_name", locale="en") == "🇬🇧 English"
    assert t("language.native_name", locale="kk") == "🇰🇿 Қазақша"
    assert t("language.native_name", locale="uz") == "🇺🇿 O'zbek"


def test_untranslated_key_renders_slug_not_uz(tmp_path):
    # PO 2026-07-19: a known key untranslated in the SELECTED locale renders the SLUG (the key), never the uz text,
    # never KeyError. A genuinely-unknown key (in no catalog) still raises. Exercised with a synthetic temp catalog
    # because every shipped locale is fully translated.
    original_dir = i18n._LOCALES_DIR
    try:
        _write_po(tmp_path, "uz", _SYNTH_UZ)
        _write_po(tmp_path, "ru", _SYNTH_RU_EMPTY)
        i18n._LOCALES_DIR = tmp_path
        i18n.reload()

        assert i18n.t("x.only_uz", locale="ru") == "x.only_uz"  # slug, NOT the uz text
        assert i18n.t("x.only_uz", locale="uz") == "Faqat uz matni"  # reference is complete → real text
        with pytest.raises(KeyError):
            i18n.t("genuinely.unknown", locale="ru")  # in no catalog → still loud

        # Plural: untranslated in ru → the plural msgid slug; uz still formats its own form.
        assert i18n.ngettext("p.demo", "p.demo.other", 5, locale="ru") == "p.demo.other"
        assert i18n.ngettext("p.demo", "p.demo.other", 1, locale="ru") == "p.demo"
        assert i18n.ngettext("p.demo", "p.demo.other", 5, locale="uz") == "5 dona"
    finally:
        i18n._LOCALES_DIR = original_dir
        i18n.reload()


def test_unknown_locale_falls_back_to_default():
    assert "xush kelibsiz" in t("start.welcome", locale="zz")  # unknown LOCALE → the default (uz) translation


# ─────────────────────────────── contextvar drives the locale ───────────────────────────────


def test_contextvar_drives_locale():
    token = set_locale("ru")
    try:
        assert current_locale.get() == "ru"
        assert t("settings.language.changed") == "✅ Язык изменён"  # bare t() renders ru via the contextvar
        assert t("btn.cancel") == "❌ Отмена"  # ru translation, not uz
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


def test_ngettext_uses_locale_forms():
    # ru/en are fully translated: each returns its OWN plural forms, selected by that locale's plural rule
    # (ru is 3-form: n=5 → "few" → "файлов"). A synthetic untranslated plural → slug is covered above.
    assert ngettext("files.count", "files.count.other", 1, locale="ru") == "1 файл"
    assert ngettext("files.count", "files.count.other", 5, locale="ru") == "5 файлов"
    assert ngettext("files.count", "files.count.other", 1, locale="en") == "1 file"
    assert ngettext("files.count", "files.count.other", 5, locale="en") == "5 files"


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
