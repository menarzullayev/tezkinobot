"""content_votes + content_comments + comment_reports (Tezkino UGC).

Revision ID: 0006_content_engagement
Revises: 0005_viewer_profiles
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006_content_engagement"
down_revision: str | None = "0005_viewer_profiles"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "content_votes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("mediacontent_id", sa.Integer(), nullable=False),
        sa.Column("value", sa.String(length=16), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(["user_telegram_id"], ["users.telegram_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["mediacontent_id"], ["mediacontent.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.telegram_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.telegram_id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_telegram_id", "mediacontent_id", name="uq_content_vote_user_content"
        ),
        comment="Tezkino user like/dislike per title",
    )
    op.create_index("ix_content_votes_user_telegram_id", "content_votes", ["user_telegram_id"])
    op.create_index("ix_content_votes_mediacontent_id", "content_votes", ["mediacontent_id"])

    op.create_table(
        "content_comments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("mediacontent_id", sa.Integer(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="visible"),
        sa.Column("report_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(["user_telegram_id"], ["users.telegram_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["mediacontent_id"], ["mediacontent.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.telegram_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.telegram_id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        comment="Tezkino user comments on titles",
    )
    op.create_index(
        "ix_content_comments_user_telegram_id", "content_comments", ["user_telegram_id"]
    )
    op.create_index("ix_content_comments_mediacontent_id", "content_comments", ["mediacontent_id"])

    op.create_table(
        "comment_reports",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("comment_id", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(["user_telegram_id"], ["users.telegram_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["comment_id"], ["content_comments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.telegram_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.telegram_id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_telegram_id", "comment_id", name="uq_comment_report_user_comment"
        ),
        comment="Per-user reports on comments",
    )
    op.create_index("ix_comment_reports_user_telegram_id", "comment_reports", ["user_telegram_id"])
    op.create_index("ix_comment_reports_comment_id", "comment_reports", ["comment_id"])


def downgrade() -> None:
    op.drop_table("comment_reports")
    op.drop_table("content_comments")
    op.drop_table("content_votes")
