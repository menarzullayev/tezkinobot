"""Tezkino-native content engagement: votes + comments (user-level, not profile-scoped)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.db.models.base import AuditMixin, Base

if TYPE_CHECKING:
    from core.db.models.media import MediaContent
    from core.db.models.user import User


class ContentVote(Base, AuditMixin):
    """One like/dislike per telegram user per title."""

    __tablename__ = "content_votes"
    __table_args__ = (
        UniqueConstraint(
            "user_telegram_id", "mediacontent_id", name="uq_content_vote_user_content"
        ),
        {"comment": "Tezkino user like/dislike per title"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_telegram_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.telegram_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
        comment="Voter telegram id.",
    )
    mediacontent_id: Mapped[int] = mapped_column(
        ForeignKey("mediacontent.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
        comment="Voted title.",
    )
    value: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        comment="like | dislike",
    )

    user: Mapped[User] = relationship("User", foreign_keys=[user_telegram_id])
    mediacontent: Mapped[MediaContent] = relationship("MediaContent")


class ContentComment(Base, AuditMixin):
    """User comment on a title; soft-hidden via status."""

    __tablename__ = "content_comments"
    __table_args__ = ({"comment": "Tezkino user comments on titles"},)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_telegram_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.telegram_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
        comment="Author telegram id.",
    )
    mediacontent_id: Mapped[int] = mapped_column(
        ForeignKey("mediacontent.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
        comment="Commented title.",
    )
    body: Mapped[str] = mapped_column(
        Text, nullable=False, comment="Comment text (max 800 enforced in API)."
    )
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="visible",
        comment="visible | hidden",
    )
    report_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        comment="Unique reporters counted toward auto-hide.",
    )

    user: Mapped[User] = relationship("User", foreign_keys=[user_telegram_id])
    mediacontent: Mapped[MediaContent] = relationship("MediaContent")


class CommentReport(Base, AuditMixin):
    """One report per user per comment (dedupe for auto-hide threshold)."""

    __tablename__ = "comment_reports"
    __table_args__ = (
        UniqueConstraint("user_telegram_id", "comment_id", name="uq_comment_report_user_comment"),
        {"comment": "Per-user reports on comments"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_telegram_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.telegram_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    comment_id: Mapped[int] = mapped_column(
        ForeignKey("content_comments.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    user: Mapped[User] = relationship("User", foreign_keys=[user_telegram_id])
    comment: Mapped[ContentComment | None] = relationship("ContentComment")
