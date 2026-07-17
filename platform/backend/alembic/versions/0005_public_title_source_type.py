"""public_titles.source_type + stream_url — ADR-013 hybrid serving.

Adds the source discriminator so a catalog film can be served either via the proven Telegram MTProto Range path
(`source_type='telegram'`, the existing `channel_message_id` flow) OR by proxying/redirecting to a crawled public
stream URL (`source_type='proxy'`, `stream_url`). `youtube_embed` is reserved for Phase 3 (not wired).

`source_type` is NOT NULL with `server_default 'telegram'` so every existing row (e.g. merlin-65) backfills to the
telegram path → zero behaviour-change. `stream_url` is nullable (only proxy titles carry it). Dialect-portable:
SQLite recreates the table via `batch_alter_table`, Postgres issues `ALTER TABLE ... ADD COLUMN`. Reversible.

Revision ID: 0005_public_title_source_type
Revises: 0004_public_title_access_policy
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0005_public_title_source_type"
down_revision: Union[str, None] = "0004_public_title_access_policy"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("public_titles", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "source_type",
                sa.String(length=16),
                nullable=False,
                server_default=sa.text("'telegram'"),
            )
        )
        batch_op.add_column(sa.Column("stream_url", sa.String(length=2048), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("public_titles", schema=None) as batch_op:
        batch_op.drop_column("stream_url")
        batch_op.drop_column("source_type")
