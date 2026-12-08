"""Reel-funnel film codes (ADR-024).

A viewer types a code off an Instagram/TikTok/YouTube reel to reach a film. ADR-024 made two decisions that
shape this table:

* **Per-platform attribution.** The SAME film carries a DIFFERENT code on each platform, so the code the
  viewer types tells us which platform drove them. One film → many codes, each tagged with a platform.
* **One global code namespace.** A viewer types a bare number and the bot must resolve it to exactly one
  (film, platform). So `code` is unique across the WHOLE table, not merely per film or per platform — that
  single global UNIQUE is the whole correctness guarantee.

This is deliberately SEPARATE from `MediaContent.custom_code` ("as-18390"), which is the streaming bridge id
(tezkino_id, ADR-012) and is NOT a marketing code. These reel codes are minted by `core.services.code_mint`;
the bridge id is left untouched.

Auto codes are pure digits, variable length (min 3), grown as the space fills (ADR-024). Custom codes
(TITANIK, TIK-TITANIK) must contain a non-digit, which keeps them in a namespace disjoint from the numeric
auto codes — a custom code can never collide with a mintable number.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.db.models.base import Base
from core.db.models.enums import StrEnumWithMeta

if TYPE_CHECKING:
    from core.db.models.media import MediaContent


class CodePlatform(StrEnumWithMeta):
    """The acquisition channel a code is printed on — the attribution dimension (ADR-024).

    ``direct`` is the canonical/default: it is the code shown IN the app and used for organic shares and any
    link that has no platform context. The rest are the paid/reel channels.
    """

    DIRECT = (
        "direct",
        "To'g'ridan-to'g'ri",
        "Ilovada ko'rinadigan asosiy kod; organik/to'g'ridan havolalar.",
    )
    INSTAGRAM = ("instagram", "Instagram", "Instagram reel.")
    TIKTOK = ("tiktok", "TikTok", "TikTok reel.")
    YOUTUBE = ("youtube", "YouTube", "YouTube Shorts/video.")
    TELEGRAM = ("telegram", "Telegram", "Telegram kanal/reklama.")
    FACEBOOK = ("facebook", "Facebook", "Facebook reel/reklama.")


class ContentCode(Base):
    """One code for one film on one platform (ADR-024).

    ``code`` is UNIQUE across the entire table — the single global namespace a bare typed number resolves
    through. ``(content_id, platform)`` is unique for AUTO codes (each film has exactly one minted code per
    platform); custom vanity codes are additional and not covered by that constraint, so a film may carry
    several custom codes.
    """

    __tablename__ = "content_codes"
    __table_args__ = (
        # THE correctness guarantee: a typed number maps to exactly one (film, platform).
        UniqueConstraint("code", name="uq_content_codes_code"),
        # One minted AUTO code per (film, platform). Partial so custom vanity codes can repeat a platform.
        Index(
            "uq_content_codes_auto_slot",
            "content_id",
            "platform",
            unique=True,
            sqlite_where=text("is_custom = 0"),
            postgresql_where=text("is_custom = false"),
        ),
        {"comment": "Reel-funnel film kodlari (ADR-024): per-platforma, global noyob."},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    content_id: Mapped[int] = mapped_column(
        ForeignKey("mediacontent.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
        comment="Qaysi film.",
    )
    code: Mapped[str] = mapped_column(
        String(64), nullable=False, comment="Terilib kiritiladigan kod (global noyob)."
    )
    # Stored as the enum's string value (CodePlatform IS a str). `Mapped[str]` is honest — a String column
    # yields a plain str on read; callers that want the member use `CodePlatform.from_value`.
    platform: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="Attribution: kod qaysi platformada chop etilgan."
    )
    is_custom: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="0",
        comment="Admin bergan vanity kod (kamida 1 harf).",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )

    content: Mapped[MediaContent] = relationship("MediaContent")

    def __repr__(self) -> str:
        return f"<ContentCode(code={self.code!r}, platform={self.platform}, content={self.content_id})>"
