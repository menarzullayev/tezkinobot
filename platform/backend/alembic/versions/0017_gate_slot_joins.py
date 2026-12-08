"""gate_slot_joins — unique (slot, viewer) joins: the CPA line item (ADR-023 #5/#10)

Revision ID: 0017_gate_slot_joins
Revises: 0016_gate_slots
Create Date: 2026-07-20
"""

import sqlalchemy as sa

from alembic import op

revision = "0017_gate_slot_joins"
down_revision = "0016_gate_slots"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "gate_slot_joins",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        # THE billing rule: a partner is paid per PERSON, not per chat_member event. Telegram re-sends on
        # every leave/rejoin, so without this one viewer could invoice a slot arbitrarily many times.
        sa.UniqueConstraint("chat_id", "telegram_id", name="uq_gate_slot_join"),
    )
    op.create_index("ix_gate_slot_joins_chat_id", "gate_slot_joins", ["chat_id"])
    op.create_index("ix_gate_slot_joins_telegram_id", "gate_slot_joins", ["telegram_id"])


def downgrade() -> None:
    op.drop_index("ix_gate_slot_joins_telegram_id", table_name="gate_slot_joins")
    op.drop_index("ix_gate_slot_joins_chat_id", table_name="gate_slot_joins")
    op.drop_table("gate_slot_joins")
