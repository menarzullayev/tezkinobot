"""core media enum'lari — FAQAT `MediaContentType` va `MovieFileType` (ADR-003 / review 1.5).

Legacy `enums.py`'dagi non-goal enum'lar (ContentRating [reyting], PaymentStatus, NotificationType,
FeedbackStatus, PermissionLevel, LogType, UserStatus) core'ga KIRMAYDI.
"""

import enum
from enum import Enum
from typing import Any, Optional


class DisplayEnumMixin(Enum):
    """Enum a'zolariga `display_name`/`description` qo'shuvchi mixin."""

    display_name: str
    description: str | None

    def __init__(self, value: Any, display_name: str, description: str | None = None):
        self.display_name = display_name
        self.description = description

    @classmethod
    def from_value(cls: type["DisplayEnumMixin"], value: Any) -> Optional["DisplayEnumMixin"]:
        for member in cls:
            if member.value == value:
                return member
        return None

    @classmethod
    def get_all_values(cls: type["DisplayEnumMixin"]) -> list[Any]:
        return [member.value for member in cls]

    @classmethod
    def get_all_display_names(cls: type["DisplayEnumMixin"]) -> list[str]:
        return [member.display_name for member in cls]

    @property
    def text(self) -> str:
        return self.display_name

    @property
    def meta(self) -> tuple[Any, str, str | None]:
        return (self.value, self.display_name, self.description)


class IntEnumWithMeta(DisplayEnumMixin, enum.IntEnum):
    """Butun sonli meta-enum."""

    def __new__(cls, value: int, display_name: str, description: str | None = None):
        obj = int.__new__(cls, value)
        obj._value_ = value
        return obj


class StrEnumWithMeta(DisplayEnumMixin, str, Enum):  # type: ignore[misc]
    """Stringli meta-enum."""

    def __new__(cls, value: str, display_name: str, description: str | None = None):
        obj = str.__new__(cls, value)
        obj._value_ = value
        return obj

    def __str__(self) -> str:
        return self.value


class MediaContentType(StrEnumWithMeta):
    """Media kontent turi — polimorfik discriminator."""

    MOVIE = ("movie", "Film", "Bitta film.")
    SERIES = ("series", "Serial", "Seriallar to'plami.")
    CARTOON = ("cartoon", "Multfilm", "Multfilm.")
    MEDIACONTENT = ("mediacontent", "Media Kontent", "Umumiy media kontent turi (polimorfik asos).")


class MovieFileType(StrEnumWithMeta):
    """Media faylining Telegramdagi turi."""

    VIDEO = ("video", "Video", "Telegram video fayli.")
    DOCUMENT = ("document", "Hujjat", "Telegram hujjat fayli (video bo'lmagan).")
    PHOTO = ("photo", "Rasm", "Telegram rasm fayli.")
