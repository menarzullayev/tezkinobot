"""Fluent output against the old .po output (tests/fixtures/i18n_old_output.json): 0 differences, and the 0007 limits.

The fixture holds the old rendering of every key in every language with the same synthetic arguments. Each Fluent
rendering must equal it exactly.
"""

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from app.presentation.bot import fluent_texts

FIXTURE: dict[str, Any] = json.loads(
    (Path(__file__).parent / "fixtures" / "i18n_old_output.json").read_text(encoding="utf-8")
)
ENTRIES: dict[str, dict[str, Any]] = FIXTURE["entries"]
CASES = [(lang, key) for lang in FIXTURE["languages"] for key in sorted(ENTRIES[lang])]


@pytest.mark.parametrize(("lang", "key"), CASES)
def test_fluent_matches_the_old_output(lang: str, key: str) -> None:
    entry = ENTRIES[lang][key]
    if entry["plural"]:
        for n, expected in entry["text"].items():
            assert fluent_texts.render_plural(lang, key, int(n), **entry["args"]) == expected
    else:
        assert fluent_texts.render(lang, key, **entry["args"]) == entry["text"]


def test_long_argument_is_rendered_whole() -> None:
    long_value = "x" * 6000
    assert fluent_texts.render("uz", "auth.restricted", uid=long_value).endswith(f"`{long_value}`")


def test_format_error_is_logged_with_key_and_language_only(caplog: pytest.LogCaptureFixture) -> None:
    marker = "ARG-MARKER-" + "VALUE"
    with caplog.at_level(logging.WARNING, logger="tezkino.i18n"):
        fluent_texts.render("uz", "auth.restricted", wrong=marker)
    messages = [record.getMessage() for record in caplog.records]
    assert messages == ["fluent format error key=auth.restricted lang=uz"]
    assert marker not in messages[0]
