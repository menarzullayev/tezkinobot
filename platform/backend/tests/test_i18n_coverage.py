"""i18n translation-coverage + drift gate (ADR-019 §6).

Every locale `messages.ftl` must be parseable and must carry EXACTLY the reference (uz) key set:
  * a locale key that uz does NOT have (drift) → hard FAIL (a stray/renamed key that fallback can't cover);
  * a uz key the locale lacks (missing) → hard FAIL (would break the per-key fallback shape);
  * a missing key in a non-reference locale → WARNING only — it renders the slug placeholder
    (PO 2026-07-19: no uz fallback), so coverage is reported, never blocked. (All shipped locales are currently
    100% translated → zero warnings; the check stays as a guard for future keys/languages.)

A malformed `messages.ftl` fails at parse time (:func:`fluent_texts.message_ids` raises ``ValueError``).
"""

import warnings

import pytest

from app.presentation.bot import fluent_texts, i18n


def _non_reference_locales():
    return sorted(loc for loc in i18n.SUPPORTED_LOCALES if loc != i18n.DEFAULT_LOCALE)


def test_reference_locale_is_discovered():
    assert i18n.DEFAULT_LOCALE in i18n.SUPPORTED_LOCALES
    assert fluent_texts.message_ids(i18n.DEFAULT_LOCALE)  # non-empty reference


@pytest.mark.parametrize("locale", _non_reference_locales())
def test_locale_ftl_parses_and_has_reference_key_set(locale):
    reference_ids = fluent_texts.message_ids(i18n.DEFAULT_LOCALE)  # malformed .ftl raises here
    locale_ids = fluent_texts.message_ids(locale)

    drift = locale_ids - reference_ids
    assert not drift, f"{locale}: keys not present in the uz reference (drift): {sorted(drift)}"

    missing = reference_ids - locale_ids
    assert not missing, f"{locale}: keys missing vs the uz reference: {sorted(missing)}"


@pytest.mark.parametrize("locale", _non_reference_locales())
def test_untranslated_coverage_is_reported_not_failed(locale):
    """Count keys the locale lacks and WARN (do not fail) — an untranslated key renders the slug placeholder, not uz."""
    reference_ids = fluent_texts.message_ids(i18n.DEFAULT_LOCALE)
    untranslated = len(reference_ids - fluent_texts.message_ids(locale))
    total = len(reference_ids)

    if untranslated:
        warnings.warn(
            f"i18n coverage: {locale} has {untranslated}/{total} untranslated keys (slug placeholder in effect).",
            stacklevel=2,
        )
    assert untranslated <= total  # trivially true — the test's purpose is the warning + parse validity


def test_malformed_ftl_raises_on_parse(tmp_path, monkeypatch):
    # A line that is neither a message nor a comment is a Junk entry: the coverage gate must reject it, not skip it.
    broken = tmp_path / "xx" / "messages.ftl"
    broken.parent.mkdir()
    broken.write_text("this is not a fluent file at all\n", encoding="utf-8")
    monkeypatch.setattr(fluent_texts, "LOCALES_DIR", tmp_path)
    with pytest.raises(ValueError, match="malformed"):
        fluent_texts.message_ids("xx")
