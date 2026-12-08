"""viewer_appearance — per-viewer UI layout + skin, synced across devices

Revision ID: 0018_viewer_appearance
Revises: 0017_gate_slot_joins
Create Date: 2026-11-13
"""

import sqlalchemy as sa

from alembic import op

revision = "0018_viewer_appearance"
down_revision = "0017_gate_slot_joins"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "viewer_appearance",
        sa.Column("telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("layout", sa.String(length=16), nullable=False),
        sa.Column("skin", sa.String(length=24), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("telegram_id"),
    )


def downgrade() -> None:
    op.drop_table("viewer_appearance")
