"""users.language — per-user bot UI locale (ADR-019 bot i18n gettext).

Adds a nullable `language` column (String(8)) to `users`. NULL = the user never chose a language → the locale
middleware resolves it to the default 'uz' (first contact is always uz; no auto `language_code` detection). New
rows get the ORM-side default 'uz'. The column is NULLABLE with NO server_default: adding it is safe on a table
with existing rows (they get NULL, read as uz), and `alembic check` sees no drift because the ORM `default='uz'`
is a Python-side default invisible to the schema.

Dialect-portable: SQLite recreates the table via `batch_alter_table`, Postgres issues a plain
`ALTER TABLE ... ADD COLUMN`. Reversible (drops the column).

Revision ID: 0012_user_language
Revises: 0011_payments_grants
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0012_user_language"
down_revision: Union[str, None] = "0011_payments_grants"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.add_column(sa.Column("language", sa.String(length=8), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_column("language")
