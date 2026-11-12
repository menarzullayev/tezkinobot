"""Telegram migration helpers."""

from __future__ import annotations

from core.services.telegram_migration.constants import pick_default_quality


def test_pick_default_quality_prefers_720p() -> None:
    assert pick_default_quality({"480p": 1, "720p": 2, "1080p": 3}) == "720p"


def test_pick_default_quality_falls_back_to_1080p() -> None:
    assert pick_default_quality({"480p": 1, "1080p": 3}) == "1080p"


def test_pick_default_quality_only_480p() -> None:
    assert pick_default_quality({"480p": 26}) == "480p"


def test_pick_default_quality_empty() -> None:
    assert pick_default_quality({}) is None
