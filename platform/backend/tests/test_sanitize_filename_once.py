"""Characterization: the two filename sanitizers (app/shared/formatting.py and app/services.py) agree on every input.

Written before one copy is removed. Both are run on the same inputs; a difference fails the test and must be reported.
"""

import pytest

from app import services
from app.shared import formatting

CASES = [
    "",
    "   ",
    "...",
    "a/b\\c",
    "/etc/passwd",
    "..\\..\\evil.exe",
    "name\x00with\x1fcontrol",
    'x<y>z:"|?*',
    ".hidden",
    "trailing. ",
    "  spaces inside  name .txt",
    "name.tar.gz",
    "ünïcode 名前.mp4",
    "a" * 300,
    "a" * 300 + ".mkv",
    "a" * 250 + "." + "x" * 20,
    "a" * 250 + ".mp4",
]


@pytest.mark.parametrize("name", CASES)
def test_both_sanitizers_agree(name: str) -> None:
    assert services.sanitize_filename(name) == formatting.sanitize_filename(name)


def test_long_names_are_capped_at_255() -> None:
    for name in CASES:
        assert len(formatting.sanitize_filename(name)) <= 255
