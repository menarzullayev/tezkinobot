"""analytics_events — server-side funnel event log (ADR-021, internal half / source of truth).

Generic `name` + JSON `props` shape rather than a column per metric: the open funnel questions (§18.5, §18.10,
pricing) are not yet detailed, and a migration per new question would guarantee the measurement never ships.

`user_ref` is nullable on purpose — NULL means anonymous traffic (browser, no verified initData), which is
itself a funnel signal now that the whole catalog is CHANNEL_GATED (§18.15).

Indexes: `name` and `created_at` singly (retention sweep filters on age), plus the composite
(name, created_at) that every "this event, in this window" funnel query uses.

Dialect-portable: plain CREATE TABLE + CREATE INDEX, no server defaults, no native enums — clean on SQLite
(current production store) and Postgres (CI) alike. Reversible.

Revision ID: 0013_analytics_events
Revises: 0012_user_language
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0013_analytics_events"
down_revision: Union[str, None] = "0012_user_language"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "analytics_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("user_ref", sa.BigInteger(), nullable=True),
        sa.Column("content_ref", sa.String(length=64), nullable=True),
        sa.Column("props", sa.Text(), nullable=False),
        # NOT NULL to match the model (`Mapped[datetime]`), filled by the ORM-side `default=utcnow` — a
        # Python-side default is invisible to the schema, so there is no server_default and no drift.
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_analytics_events_name", "analytics_events", ["name"])
    op.create_index("ix_analytics_events_user_ref", "analytics_events", ["user_ref"])
    op.create_index("ix_analytics_events_content_ref", "analytics_events", ["content_ref"])
    op.create_index("ix_analytics_events_created_at", "analytics_events", ["created_at"])
    op.create_index("ix_analytics_name_created", "analytics_events", ["name", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_analytics_name_created", table_name="analytics_events")
    op.drop_index("ix_analytics_events_created_at", table_name="analytics_events")
    op.drop_index("ix_analytics_events_content_ref", table_name="analytics_events")
    op.drop_index("ix_analytics_events_user_ref", table_name="analytics_events")
    op.drop_index("ix_analytics_events_name", table_name="analytics_events")
    op.drop_table("analytics_events")
