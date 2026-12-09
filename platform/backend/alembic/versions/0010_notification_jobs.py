"""notification_jobs — durable notification/broadcast trigger queue (EP-4 reliability quick-win #4).

Adds one platform-side table: the admin notify endpoints + reminders cron ENQUEUE a row instead of running a
large broadcast inline over HTTP (timeout ceiling, lost on a mid-broadcast crash); a single in-process worker
drains pending rows via notifications.py, and a row left 'running' by a crash is reclaimed + retried (delivery is
dedup-idempotent). See `app.infrastructure.models.NotificationJob` / `app.notification_jobs`.

Booleans-free + no enum/FTS → dialect-portable: SQLite creates the status index via batch_alter_table, Postgres
issues plain DDL. All defaults are ORM-side (rows written via the ORM) → no server_default so `alembic check`
sees no drift. Reversible.

Revision ID: 0010_notification_jobs
Revises: 0009_notifications
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010_notification_jobs"
down_revision: str | None = "0009_notifications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "notification_jobs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("params", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("result", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("notification_jobs", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_notification_jobs_status"), ["status"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("notification_jobs", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_notification_jobs_status"))
    op.drop_table("notification_jobs")
