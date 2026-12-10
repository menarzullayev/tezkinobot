"""Old output of the bot UI catalogue, per language and key, with fixed synthetic arguments (0007 item 8 baseline).

The fixture was generated from the messages.ftl catalogues before the Fluent move. Every rendering must match it: 0 differences.
Arguments are the placeholders of the reference (uz) text, each filled with its own name in angle brackets.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from app.presentation.bot import i18n

FIXTURE: dict[str, Any] = json.loads(
    (Path(__file__).parent / "fixtures" / "i18n_old_output.json").read_text(encoding="utf-8")
)
LANGS: list[str] = FIXTURE["languages"]
ENTRIES: dict[str, dict[str, Any]] = FIXTURE["entries"]
CASES = [(lang, key) for lang in LANGS for key in sorted(ENTRIES[lang])]


def test_every_language_has_the_same_keys() -> None:
    reference = set(ENTRIES["uz"])
    for lang in LANGS:
        assert set(ENTRIES[lang]) == reference, lang


@pytest.mark.parametrize(("lang", "key"), CASES)
def test_rendering_matches_the_old_output(lang: str, key: str) -> None:
    entry = ENTRIES[lang][key]
    if entry["plural"]:
        for n, expected in entry["text"].items():
            assert i18n.ngettext(key, entry["plural_msgid"], int(n), locale=lang, **entry["args"]) == expected
    else:
        assert i18n.t(key, locale=lang, **entry["args"]) == entry["text"]
