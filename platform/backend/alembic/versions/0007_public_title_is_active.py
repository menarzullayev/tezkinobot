"""public_titles.is_active — serving-suspension flag (ADR-013 Faza 2 takedown / BUSINESS.md §18.9).

Closes the legal-correctness gap where a complaint `hide` unpublished the film from BROWSE
(MediaContent.is_published=False) but left the PublicTitle directly streamable via POST /v1/ticket → GET /v1/play.
`is_active` lets a hide ALSO suspend SERVING: the serving-path lookup (`get_public_title`) filters it, so a
suspended title 404s on both endpoints.

Boolean server_default is the dialect trap: `DEFAULT 1` backfills on SQLite but ERRORs on Postgres (a boolean
column rejects an integer default), and `compare_server_default` drifts on booleans. So this migration carries NO
persisted server_default. Instead it adds the column NULLABLE, backfills existing rows to active via a Core UPDATE
whose literal renders per-dialect (`1` on SQLite, `true` on Postgres via `sa.true()`), then alters to NOT NULL.
The final column has no server_default, matching the model (`Boolean, default=True`, ORM-side only) → `alembic
check` clean on both dialects, `promo_codes.is_active` / core `users.is_active` precedent. Dialect-portable: SQLite
recreates via `batch_alter_table`, Postgres issues plain DDL. Reversible.

Revision ID: 0007_public_title_is_active
Revises: 0006_complaints
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0007_public_title_is_active"
down_revision: Union[str, None] = "0006_complaints"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Add NULLABLE (no server_default → no boolean-default DDL that breaks on Postgres / drifts in `check`).
    with op.batch_alter_table("public_titles", schema=None) as batch_op:
        batch_op.add_column(sa.Column("is_active", sa.Boolean(), nullable=True))

    # 2. Backfill existing rows to active. `sa.true()` renders the boolean literal per-dialect (1 / true), so the
    #    UPDATE is dialect-safe (a raw `SET is_active = 1` would fail on Postgres's boolean column).
    public_titles = sa.table("public_titles", sa.column("is_active", sa.Boolean()))
    op.execute(public_titles.update().values(is_active=sa.true()))

    # 3. Now every row is non-NULL → enforce NOT NULL.
    with op.batch_alter_table("public_titles", schema=None) as batch_op:
        batch_op.alter_column("is_active", existing_type=sa.Boolean(), nullable=False)


def downgrade() -> None:
    with op.batch_alter_table("public_titles", schema=None) as batch_op:
        batch_op.drop_column("is_active")
