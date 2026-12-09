"""i18n translation-coverage + drift gate (ADR-019 §6).

Every locale `.po` must be parseable and must carry EXACTLY the reference (uz) msgid set:
  * a locale msgid that uz does NOT have (drift) → hard FAIL (a stray/renamed key that fallback can't cover);
  * a uz msgid the locale lacks (missing) → hard FAIL (would break the per-key fallback shape);
  * a present-but-empty msgstr (untranslated) → WARNING only — an untranslated key renders the slug placeholder
    (PO 2026-07-19: no uz fallback), so coverage is reported, never blocked. (All shipped locales are currently
    100% translated → zero warnings; the check stays as a guard for future keys/languages.)

A malformed `.po` fails at parse time (`abort_invalid=True`).
"""

import io
import warnings

import pytest
from babel.messages.pofile import read_po

from app.presentation.bot import i18n


def _non_reference_locales():
    return sorted(loc for loc in i18n.SUPPORTED_LOCALES if loc != i18n.DEFAULT_LOCALE)


def test_reference_locale_is_discovered():
    assert i18n.DEFAULT_LOCALE in i18n.SUPPORTED_LOCALES
    assert i18n.po_message_ids(i18n.DEFAULT_LOCALE)  # non-empty reference


@pytest.mark.parametrize("locale", _non_reference_locales())
def test_locale_po_parses_and_has_reference_key_set(locale):
    reference_ids = i18n.po_message_ids(i18n.DEFAULT_LOCALE)  # abort_invalid=True → malformed .po raises here
    locale_ids = i18n.po_message_ids(locale)

    drift = locale_ids - reference_ids
    assert not drift, f"{locale}: msgids not present in the uz reference (drift): {sorted(map(str, drift))}"

    missing = reference_ids - locale_ids
    assert not missing, f"{locale}: msgids missing vs the uz reference: {sorted(map(str, missing))}"


@pytest.mark.parametrize("locale", _non_reference_locales())
def test_untranslated_coverage_is_reported_not_failed(locale):
    """Count empty msgstrs and WARN (do not fail) — an untranslated key renders the slug placeholder, not uz."""
    po = i18n._locale_dir(locale) / i18n._PO_NAME
    with po.open("rb") as fh:
        catalog = read_po(fh, abort_invalid=True)

    untranslated = 0
    total = 0
    for message in catalog:
        if not message.id:
            continue
        total += 1
        string = message.string
        translated = any(string) if isinstance(string, (list, tuple)) else bool(string)
        if not translated:
            untranslated += 1

    if untranslated:
        warnings.warn(
            f"i18n coverage: {locale} has {untranslated}/{total} untranslated keys (uz fallback in effect).",
            stacklevel=2,
        )
    assert untranslated <= total  # trivially true — the test's purpose is the warning + parse validity


def test_malformed_po_raises_on_parse():
    # abort_invalid=True is what the coverage gate relies on to reject a broken .po instead of silently skipping.
    # Use an unknown keyword: Babel treats that as malformed across versions. (A bare `msgstr` with no value
    # is NOT a good probe — Babel >=2.18 parses it as an empty translation, which this gate deliberately
    # routes to the untranslated-coverage warning above rather than a parse error.)
    broken = io.BytesIO(b"this is not a po file at all\n")
    with pytest.raises(Exception):  # noqa: B017
        read_po(broken, abort_invalid=True)
