"""Household / viewer profiles (Netflix-style named profiles under one Telegram account).

Favorites and resume are scoped by `profile_id` so each named profile keeps its own library.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Boolean, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.db.models.base import AuditMixin, Base

if TYPE_CHECKING:
    from core.db.models.user import User


class ViewerProfile(Base, AuditMixin):
    """Named viewing profile owned by a Telegram user (max N per owner, enforced in API)."""

    __tablename__ = "viewer_profiles"
    __table_args__ = (
        UniqueConstraint("owner_telegram_id", "name_key", name="uq_viewer_profile_owner_name"),
        {"comment": "Household named profiles (favorites/resume scoped per profile)"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_telegram_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.telegram_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
        comment="Owning Telegram user.",
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False, comment="Display name.")
    name_key: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        comment="Normalized lowercase name for case-insensitive uniqueness.",
    )
    color: Mapped[str] = mapped_column(
        String(16), nullable=False, default="#c96442", comment="Avatar accent color (hex)."
    )
    is_kids: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, comment="Kids profile flag."
    )

    owner: Mapped[User] = relationship(
        "User",
        back_populates="profiles",
        foreign_keys=[owner_telegram_id],
    )

    def __repr__(self) -> str:
        return f"<ViewerProfile(id={self.id}, owner={self.owner_telegram_id}, name={self.name!r})>"
