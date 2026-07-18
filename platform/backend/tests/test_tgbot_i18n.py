"""Unit tests for the bot UI string catalog (``app.tgbot.i18n``) and the human-latency helper.

The catalog is the single source of the bot's user-facing copy (Uzbek-only, CLAUDE.md rule). These tests pin:
(1) ``t()`` resolves keys to the Uzbek string and interpolates params; (2) an unknown key fails loudly;
(3) every catalog template still renders to *balanced* HTML through ``md_to_html`` — i.e. no copy edit ever
leaves a stray ``**`` that would make Telegram reject the send; (4) ``_human_latency`` stays in its band.
"""

import re

import pytest

from app.tgbot.i18n import _CATALOG, DEFAULT_LOCALE, t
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


# ─────────────────────────────── t() lookup + interpolation ───────────────────────────────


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


def test_t_default_locale_is_uz():
    assert DEFAULT_LOCALE == "uz"
    assert set(_CATALOG) == {"uz"}  # single locale today; RU is a later drop-in


# ─────────────────────────────── copy stays markup-safe ───────────────────────────────


@pytest.mark.parametrize("key", list(_CATALOG[DEFAULT_LOCALE]))
def test_every_catalog_template_renders_balanced_html(key):
    # Run the raw template through the same send-boundary converter the bot uses. Placeholders like
    # ``{name}`` carry no markers, so an unformatted template is a valid balanced-tag check on the copy.
    _assert_balanced_tags(md_to_html(_CATALOG[DEFAULT_LOCALE][key]))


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
