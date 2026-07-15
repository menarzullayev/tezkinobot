"""resume.duration_seconds — umumiy davomiylik (ADR-004 core resume seam, EP-2 cross-device progress).

Bir ustunli qo'shimcha: `resume.duration_seconds` INTEGER NULL. Cross-device "Davom ettirish" kartasidagi
progress bar uchun (position_seconds / duration_seconds). Nullable — brauzer metadatani bermasa NULL.
Dialekt-xavfsiz (add/drop column barcha dialektlarda). `downgrade()` to'liq teskari (CONSTITUTION §4).

Revision ID: 0003_resume_duration
Revises: 0002_mediacontent_poster_url
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0003_resume_duration"
down_revision: Union[str, None] = "0002_mediacontent_poster_url"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "resume",
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("resume", "duration_seconds")
