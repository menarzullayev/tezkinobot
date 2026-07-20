"""login_codes: request context for the /login confirmation (ADR-022).

`/auth/generate-code` is unauthenticated, and `/start <CODE>` used to bind a code with no confirmation at
all — a one-tap device-code phishing chain. ADR-022 moves claiming behind a typed `/login <CODE>` PLUS a
confirmation, and a confirmation is only worth something if it shows WHAT is being approved. These two
columns carry that context.

Both nullable with no server default: safe to add to a table with live rows (they read as "unknown"), and
`alembic check` sees no drift because nothing is defaulted server-side.

Dialect-portable: `batch_alter_table` so SQLite recreates the table and Postgres issues plain ADD COLUMN.
Reversible. Revision id kept well under the 32-char `alembic_version.version_num` limit.

Revision ID: 0014_login_code_context
Revises: 0013_analytics_events
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0014_login_code_context"
down_revision: Union[str, None] = "0013_analytics_events"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("login_codes", schema=None) as batch_op:
        batch_op.add_column(sa.Column("request_ip", sa.String(length=45), nullable=True))
        batch_op.add_column(sa.Column("device_label", sa.String(length=64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("login_codes", schema=None) as batch_op:
        batch_op.drop_column("device_label")
        batch_op.drop_column("request_ip")
