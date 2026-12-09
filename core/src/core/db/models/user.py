"""core-owned foydalanuvchi identity (ADR-003 D3).

Ozg'in identity: telegram_id (PK) + find/watch/resume/favorites uchun kerakli minimal maydonlar.
Legacy User'ning OUT qismlari OLIB TASHLANGAN: `status`/`permission_level` (OUT enum), `referrer_id`,
`error_link_complaint_unix`, 9 ta OUT relationship (subscriptions/transactions/notifications/feedbacks/
ratings/preferences/audit_logs/user_activities/search_history) va `get_localized_text`.
`favorites`/`resume_positions` relationship'lari Task 7'da qo'shiladi.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.db.models.base import AuditMixin, Base

if TYPE_CHECKING:
    from core.db.models.library import Favorite, ResumePosition
    from core.db.models.profile import ViewerProfile


class User(Base, AuditMixin):
    """Foydalanuvchi identity (core-owned, telegram_id PK)."""

    __tablename__ = "users"
    __table_args__ = {"comment": "Foydalanuvchi identity (core-owned)"}

    telegram_id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=False,
        comment="Telegram foydalanuvchi IDsi (PK).",
    )
    first_name: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="Ism.")
    last_name: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="Familiya.")
    username: Mapped[str | None] = mapped_column(
        String(32), nullable=True, index=True, comment="Telegram username."
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False, comment="Foydalanuvchi faolmi."
    )
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
        comment="Oxirgi faollik vaqti (UTC).",
    )
    # Active household profile (cross-device). Nullable until first ensure_default_profile.
    active_profile_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("viewer_profiles.id", ondelete="SET NULL"),
        nullable=True,
        comment="Currently selected ViewerProfile id.",
    )

    # Net-new domen (Task 7) — resume/favorites. `user_telegram_id` FK bilan disambiguation
    # (AuditMixin created_by/updated_by ham users.telegram_id'ga FK bo'lgani uchun).
    favorites: Mapped[list[Favorite]] = relationship(
        "Favorite",
        back_populates="user",
        foreign_keys="Favorite.user_telegram_id",
        cascade="all, delete-orphan",
    )
    resume_positions: Mapped[list[ResumePosition]] = relationship(
        "ResumePosition",
        back_populates="user",
        foreign_keys="ResumePosition.user_telegram_id",
        cascade="all, delete-orphan",
    )
    profiles: Mapped[list[ViewerProfile]] = relationship(
        "ViewerProfile",
        back_populates="owner",
        foreign_keys="ViewerProfile.owner_telegram_id",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<User(telegram_id={self.telegram_id}, username='{self.username or 'N/A'}')>"
