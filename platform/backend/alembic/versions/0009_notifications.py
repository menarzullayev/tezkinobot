"""notifications — retention engine tables (EP-4): prefs + follows + send log.

Creates three platform-side tables:
  * notification_prefs — per-user (telegram_id PK) category opt-in booleans (new_content/new_episode/reminders/
    promos). Booleans carry Python-side defaults only (rows written via the ORM) → no server_default / boolean
    dialect trap and `alembic check` sees no drift.
  * title_follows — a user following a title/series by public numeric_id (NO FK: film lives in the core store).
    Unique per (user, title).
  * notification_log — dedup + audit; unique per (user, dedup_key) so an event never double-sends (idempotent).

Dialect-portable (no enum/FTS): SQLite recreates via batch_alter_table, Postgres issues plain DDL. Reversible.

Revision ID: 0009_notifications
Revises: 0008_public_title_stream_variants
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0009_notifications"
down_revision: Union[str, None] = "0008_public_title_stream_variants"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "notification_prefs",
        sa.Column("user_telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("new_content", sa.Boolean(), nullable=False),
        sa.Column("new_episode", sa.Boolean(), nullable=False),
        sa.Column("reminders", sa.Boolean(), nullable=False),
        sa.Column("promos", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("user_telegram_id"),
    )

    op.create_table(
        "title_follows",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("numeric_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_telegram_id", "numeric_id", name="uq_follow_user_title"),
    )
    with op.batch_alter_table("title_follows", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_title_follows_user_telegram_id"), ["user_telegram_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_title_follows_numeric_id"), ["numeric_id"], unique=False)

    op.create_table(
        "notification_log",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("dedup_key", sa.String(length=128), nullable=False),
        sa.Column("sent_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_telegram_id", "dedup_key", name="uq_notiflog_user_key"),
    )
    with op.batch_alter_table("notification_log", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_notification_log_user_telegram_id"), ["user_telegram_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("notification_log", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_notification_log_user_telegram_id"))
    op.drop_table("notification_log")

    with op.batch_alter_table("title_follows", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_title_follows_numeric_id"))
        batch_op.drop_index(batch_op.f("ix_title_follows_user_telegram_id"))
    op.drop_table("title_follows")

    op.drop_table("notification_prefs")
