"""public_titles.access_policy — per-title watch-access gate (ADR-011).

Adds a NOT NULL `access_policy` column with `server_default 'free_public'` so every existing row backfills to
FREE_PUBLIC → the ticket path keeps issuing anonymous play-URLs (zero behavior-change). CHANNEL_GATED / PREMIUM /
PAY_PER_FILM are opt-in per title. Dialect-portable: SQLite recreates the table via `batch_alter_table`, Postgres
issues `ALTER TABLE ... ADD COLUMN ... NOT NULL DEFAULT` (both backfill existing rows). Reversible.

Revision ID: 0004_public_title_access_policy
Revises: 0003_promo_code
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0004_public_title_access_policy"
down_revision: Union[str, None] = "0003_promo_code"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("public_titles", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "access_policy",
                sa.String(length=32),
                nullable=False,
                server_default=sa.text("'free_public'"),
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("public_titles", schema=None) as batch_op:
        batch_op.drop_column("access_policy")
