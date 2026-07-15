"""public_titles.stream_variants — per-quality proxy stream URLs (ADR-013 Faza 1b, quality selector).

Stores all crawled http(s) qualities as a JSON string map {"1080p": url, "720p": url, "480p": url} for
source_type='proxy' titles, so /v1/play can serve a caller-chosen quality instead of the single `stream_url`
(which stays the default/highest for backward-compat). NULL for telegram-sourced titles and pre-existing rows
until the backfill runs. A plain nullable Text column — no server_default, so no boolean-style dialect trap and
`alembic check` stays clean on SQLite + Postgres. Dialect-portable (SQLite batch recreate, Postgres plain DDL).
Reversible.

Revision ID: 0008_public_title_stream_variants
Revises: 0007_public_title_is_active
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0008_public_title_stream_variants"
down_revision: Union[str, None] = "0007_public_title_is_active"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("public_titles", schema=None) as batch_op:
        batch_op.add_column(sa.Column("stream_variants", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("public_titles", schema=None) as batch_op:
        batch_op.drop_column("stream_variants")
