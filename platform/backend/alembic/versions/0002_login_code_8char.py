"""login_codes.code 6 -> 8 chars (SEC3: larger login-code keyspace, ~1300x).

Widening only (safe, no data loss). `op.batch_alter_table` is portable: SQLite recreates the table, Postgres
issues a direct ALTER COLUMN TYPE.

Revision ID: 0002_login_code_8char
Revises: 0001_platform_baseline
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0002_login_code_8char"
down_revision: Union[str, None] = "0001_platform_baseline"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("login_codes") as batch:
        batch.alter_column("code", existing_type=sa.String(6), type_=sa.String(8), existing_nullable=False)


def downgrade() -> None:
    with op.batch_alter_table("login_codes") as batch:
        batch.alter_column("code", existing_type=sa.String(8), type_=sa.String(6), existing_nullable=False)
