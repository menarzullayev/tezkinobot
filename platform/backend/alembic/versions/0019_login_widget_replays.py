"""login_widget_replays — durable single-use widget payload hashes (SEC14 / ADR-025)

Revision ID: 0019_login_widget_replays
Revises: 0017_gate_slot_joins
Create Date: 2026-08-02
"""

import sqlalchemy as sa

from alembic import op

revision = "0019_login_widget_replays"
down_revision = "0018_viewer_appearance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "login_widget_replays",
        sa.Column("hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("hash"),
    )
    op.create_index("ix_login_widget_replays_expires_at", "login_widget_replays", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_login_widget_replays_expires_at", table_name="login_widget_replays")
    op.drop_table("login_widget_replays")
