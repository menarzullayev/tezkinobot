"""complaints — notice-and-takedown reports (ADR-013 Faza 2 / BUSINESS.md §18.9).

Creates the platform-side `complaints` table: a user (or anonymous visitor) flags a catalog film by its public
`numeric_id`; an admin reviews and hides / deletes / dismisses it. The takedown ACTION reaches into the separate
core store (set_published / delete_content) — this table only records the report + the admin's disposition, so
there is NO FK to the core catalog (separate store; the film may already be gone).

`numeric_id` is indexed (admins list/filter by film). `status` (open|dismissed|actioned) + `action_taken`
(hidden|deleted) carry Python-side defaults only (no server_default) — rows are always written via the ORM, so
`alembic check` sees no drift. Dialect-portable (no enum/FTS): SQLite recreates via `batch_alter_table`, Postgres
issues plain DDL. Reversible.

Revision ID: 0006_complaints
Revises: 0005_public_title_source_type
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0006_complaints"
down_revision: Union[str, None] = "0005_public_title_source_type"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "complaints",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("numeric_id", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("reporter_ref", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("action_taken", sa.String(length=16), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("complaints", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_complaints_numeric_id"), ["numeric_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("complaints", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_complaints_numeric_id"))

    op.drop_table("complaints")
