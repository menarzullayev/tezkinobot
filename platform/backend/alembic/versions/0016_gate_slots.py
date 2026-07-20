"""gate_slots — partner channels sold a place in the gate (ADR-023 #5/#10)

Revision ID: 0016_gate_slots
Revises: 0015_gate_intents
Create Date: 2026-07-20

Revision ids stay <= 32 chars (Postgres ``alembic_version.version_num`` is VARCHAR(32); see 0008's rename).
"""

from alembic import op
import sqlalchemy as sa

revision = "0016_gate_slots"
down_revision = "0015_gate_intents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "gate_slots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("title", sa.String(length=128), nullable=False),
        sa.Column("invite_url", sa.String(length=512), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("1"), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("priority", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("joins_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    # One slot per chat: selling the same channel twice would double-bill it and double-show it.
    op.create_index("ix_gate_slots_chat_id", "gate_slots", ["chat_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_gate_slots_chat_id", table_name="gate_slots")
    op.drop_table("gate_slots")
