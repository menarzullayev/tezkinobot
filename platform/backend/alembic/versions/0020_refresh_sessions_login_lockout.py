"""SEC6 refresh_sessions + SEC3 login_codes lockout columns

Revision ID: 0020_refresh_sessions_login_lockout
Revises: 0019_login_widget_replays
Create Date: 2026-08-02
"""

from alembic import op
import sqlalchemy as sa

revision = "0020_refresh_sessions_login_lockout"
down_revision = "0019_login_widget_replays"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "refresh_sessions",
        sa.Column("jti", sa.String(length=36), nullable=False),
        sa.Column("family_id", sa.String(length=36), nullable=False),
        sa.Column("telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("replaced_by_jti", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("jti"),
    )
    op.create_index("ix_refresh_sessions_family_id", "refresh_sessions", ["family_id"])
    op.create_index("ix_refresh_sessions_telegram_id", "refresh_sessions", ["telegram_id"])

    with op.batch_alter_table("login_codes") as batch_op:
        batch_op.add_column(sa.Column("failed_attempts", sa.Integer(), server_default="0", nullable=False))
        batch_op.add_column(sa.Column("locked_until", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("login_codes") as batch_op:
        batch_op.drop_column("locked_until")
        batch_op.drop_column("failed_attempts")

    op.drop_index("ix_refresh_sessions_telegram_id", table_name="refresh_sessions")
    op.drop_index("ix_refresh_sessions_family_id", table_name="refresh_sessions")
    op.drop_table("refresh_sessions")
