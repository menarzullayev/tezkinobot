"""telegram_variants helpers."""

from app.infrastructure.telegram_variants import (
    dump_telegram_variants,
    list_telegram_qualities,
    normalize_telegram_variants,
    parse_telegram_variants,
    pick_telegram_message_id,
)


class _Entry:
    def __init__(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, k, v)


def test_normalize_variants():
    assert normalize_telegram_variants({"720p-2": 4, "480p-2": 3, "1080p-3": 5}) == {
        "720p": 4,
        "480p": 3,
        "1080p": 5,
    }


def test_pick_message_id_prefers_quality():
    entry = _Entry(
        channel_message_id=99,
        telegram_variants=dump_telegram_variants({"480p": 3, "720p": 4, "1080p": 5}),
    )
    assert pick_telegram_message_id(entry, quality="1080p") == 5
    assert pick_telegram_message_id(entry) == 4


def test_list_qualities_sorted():
    entry = _Entry(telegram_variants='{"480p":3,"720p":4,"1080p":5}')
    assert list_telegram_qualities(entry) == ["1080p", "720p", "480p"]


def test_parse_roundtrip():
    raw = dump_telegram_variants({"720p": 4})
    assert parse_telegram_variants(raw) == {"720p": 4}
