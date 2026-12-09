"""core net-new domen: Favorite + ResumePosition (ADR-003 — legacy'da bu jadvallar YO'Q).

FK'lar core-owned `users.telegram_id` va `mediacontent.id`'ga. `user` relationship'i
`user_telegram_id` FK bilan disambiguation qilinadi (AuditMixin created_by/updated_by ham
`users.telegram_id`'ga FK).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.db.models.base import AuditMixin, Base

if TYPE_CHECKING:
    from core.db.models.media import Episode, MediaContent
    from core.db.models.profile import ViewerProfile
    from core.db.models.user import User


class Favorite(Base, AuditMixin):
    """Foydalanuvchining sevimli kontenti (per viewer profile)."""

    __tablename__ = "favorites"
    __table_args__ = (
        UniqueConstraint(
            "user_telegram_id",
            "profile_id",
            "mediacontent_id",
            name="uq_favorite_user_profile_content",
        ),
        {"comment": "Foydalanuvchi sevimlilari"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_telegram_id: Mapped[int] = mapped_column(
        ForeignKey("users.telegram_id", ondelete="CASCADE"),
        index=True,
        comment="Sevimlini qo'shgan foydalanuvchi.",
    )
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("viewer_profiles.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
        comment="Household profile that owns this favorite.",
    )
    mediacontent_id: Mapped[int] = mapped_column(
        ForeignKey("mediacontent.id", ondelete="CASCADE"), index=True, comment="Sevimli kontent."
    )

    user: Mapped[User] = relationship(
        "User", back_populates="favorites", foreign_keys=[user_telegram_id]
    )
    profile: Mapped[ViewerProfile] = relationship("ViewerProfile", foreign_keys=[profile_id])
    mediacontent: Mapped[MediaContent] = relationship("MediaContent")

    def __repr__(self) -> str:
        return f"<Favorite(user={self.user_telegram_id}, profile={self.profile_id}, content={self.mediacontent_id})>"


class ResumePosition(Base, AuditMixin):
    """Davom ettirish (resume) pozitsiyasi — kontent yoki epizod bo'yicha (per viewer profile)."""

    __tablename__ = "resume"
    __table_args__ = (
        UniqueConstraint(
            "user_telegram_id",
            "profile_id",
            "mediacontent_id",
            "episode_id",
            name="uq_resume_user_profile_content_episode",
        ),
        {"comment": "Davom ettirish pozitsiyalari"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_telegram_id: Mapped[int] = mapped_column(
        ForeignKey("users.telegram_id", ondelete="CASCADE"), index=True, comment="Foydalanuvchi."
    )
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("viewer_profiles.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
        comment="Household profile that owns this resume row.",
    )
    mediacontent_id: Mapped[int] = mapped_column(
        ForeignKey("mediacontent.id", ondelete="CASCADE"), index=True, comment="Kontent."
    )
    episode_id: Mapped[int | None] = mapped_column(
        ForeignKey("episodes.id", ondelete="CASCADE"),
        nullable=True,
        comment="Epizod (serial bo'lsa).",
    )
    position_seconds: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False, comment="To'xtatilgan pozitsiya (soniya)."
    )
    # Umumiy davomiylik (soniya) — cross-device "davom ettirish" progress bar uchun. Nullable: brauzer
    # metadatani bermasa NULL (ADR-004 core resume seam). Migration 0003.
    duration_seconds: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="Umumiy davomiylik (soniya) — progress bar uchun."
    )

    user: Mapped[User] = relationship(
        "User", back_populates="resume_positions", foreign_keys=[user_telegram_id]
    )
    profile: Mapped[ViewerProfile] = relationship("ViewerProfile", foreign_keys=[profile_id])
    mediacontent: Mapped[MediaContent] = relationship("MediaContent")
    episode: Mapped[Episode | None] = relationship("Episode")

    def __repr__(self) -> str:
        return (
            f"<ResumePosition(user={self.user_telegram_id}, profile={self.profile_id}, "
            f"content={self.mediacontent_id}, pos={self.position_seconds}s)>"
        )
