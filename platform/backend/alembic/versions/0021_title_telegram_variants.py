"""public_titles.telegram_variants — per-quality storage message ids (ADR-027 POC).

Revision ID: 0021_title_telegram_variants
Revises: 0020_refresh_sessions_lockout
Create Date: 2026-08-25
"""

import sqlalchemy as sa

from alembic import op

revision = "0021_title_telegram_variants"
down_revision = "0020_refresh_sessions_lockout"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("public_titles") as batch_op:
        batch_op.add_column(sa.Column("telegram_variants", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("public_titles") as batch_op:
        batch_op.drop_column("telegram_variants")
