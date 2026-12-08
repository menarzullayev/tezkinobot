"""gate_intents — remember the film a viewer was blocked on (ADR-023 #6/#7)

Revision ID: 0015_gate_intents
Revises: 0014_login_code_context
Create Date: 2026-07-20

Revision ids stay <= 32 chars: ``alembic_version.version_num`` is VARCHAR(32) on Postgres, and a longer id
silently works on SQLite while making the migration unappliable in production (see 0008's rename).
"""

import sqlalchemy as sa

from alembic import op

revision = "0015_gate_intents"
down_revision = "0014_login_code_context"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "gate_intents",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("content_ref", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    # Unique: one live intent per viewer — the LAST film they were blocked on. Resuming a stale one is worse
    # than resuming none, so newer intents replace rather than accumulate.
    op.create_index("ix_gate_intents_telegram_id", "gate_intents", ["telegram_id"], unique=True)
    # Age sweep: unfulfilled intents must not accumulate (SQLite, single box — ADR-021 retention rule).
    op.create_index("ix_gate_intents_created_at", "gate_intents", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_gate_intents_created_at", table_name="gate_intents")
    op.drop_index("ix_gate_intents_telegram_id", table_name="gate_intents")
    op.drop_table("gate_intents")
