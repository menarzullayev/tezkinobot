"""mediacontent.poster_url — poster rasm public URLi (display metadata, ADR-003).

Bir ustunli qo'shimcha: `mediacontent.poster_url` VARCHAR(1024) NULL. `thumbnail_file_id` bilan mos display
metadata (public rasm URLi), stream manbasi EMAS — shu bois public read DTO'da xavfsiz. Dialekt-xavfsiz
(add/drop column barcha dialektlarda). `downgrade()` to'liq teskari (CONSTITUTION §4).

Revision ID: 0002_mediacontent_poster_url
Revises: 0001_core_baseline
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0002_mediacontent_poster_url"
down_revision: Union[str, None] = "0001_core_baseline"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "mediacontent",
        sa.Column("poster_url", sa.String(1024), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("mediacontent", "poster_url")
