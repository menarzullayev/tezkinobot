"""content_codes — reel-funnel per-platform film codes (ADR-024).

New child table: one row per (film, platform) code, plus admin vanity codes. A single GLOBAL UNIQUE(code) is
the correctness guarantee — a typed number resolves to exactly one (film, platform). A partial unique index
enforces one AUTO code per (film, platform) while letting custom codes repeat a platform.

Deliberately additive: `MediaContent.numeric_id`/`custom_code` are left untouched (the latter is the streaming
bridge, ADR-012). Dialect-safe: the partial index carries both a sqlite and a postgres predicate.

Revision ID: 0004_content_codes
Revises: 0003_resume_duration
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0004_content_codes"
down_revision: Union[str, None] = "0003_resume_duration"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "content_codes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("content_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("platform", sa.String(length=16), nullable=False),
        sa.Column("is_custom", sa.Boolean(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["content_id"], ["mediacontent.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_content_codes_code"),
        comment="Reel-funnel film kodlari (ADR-024): per-platforma, global noyob.",
    )
    op.create_index("ix_content_codes_content_id", "content_codes", ["content_id"])
    # One minted AUTO code per (film, platform). Partial so custom vanity codes may repeat a platform.
    op.create_index(
        "uq_content_codes_auto_slot",
        "content_codes",
        ["content_id", "platform"],
        unique=True,
        sqlite_where=sa.text("is_custom = 0"),
        postgresql_where=sa.text("is_custom = false"),
    )


def downgrade() -> None:
    op.drop_index("uq_content_codes_auto_slot", table_name="content_codes")
    op.drop_index("ix_content_codes_content_id", table_name="content_codes")
    op.drop_table("content_codes")
