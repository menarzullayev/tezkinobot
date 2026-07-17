"""PromoCode domeni — funnel attribution jadvallari (ADR-010 §18.1).

`promo_codes` (marketing kod-metadatasi: campaign/source/max_uses/expires) + `promo_redemptions`
(attribution yozuvi, (promo_code_id, user_ref) bo'yicha idempotent). Dialect-portable (enum/FTS yo'q):
SQLite/Postgres'da ishlaydi. SQLite uchun `batch_alter_table` (baseline uslubi bilan bir xil).
`user_ref` = telegram_id (BigInteger); `content_id` = katalog numeric_id — cross-store, enforced FK yo'q.

Revision ID: 0003_promo_code
Revises: 0002_login_code_8char
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0003_promo_code"
down_revision: Union[str, None] = "0002_login_code_8char"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "promo_codes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("content_id", sa.Integer(), nullable=True),
        sa.Column("campaign", sa.String(length=255), nullable=True),
        sa.Column("source", sa.String(length=64), nullable=True),
        sa.Column("max_uses", sa.Integer(), nullable=True),
        sa.Column("uses_count", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("promo_codes", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_promo_codes_code"), ["code"], unique=True)
        batch_op.create_index(batch_op.f("ix_promo_codes_content_id"), ["content_id"], unique=False)

    op.create_table(
        "promo_redemptions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("promo_code_id", sa.Integer(), nullable=False),
        sa.Column("user_ref", sa.BigInteger(), nullable=False),
        sa.Column("content_id", sa.Integer(), nullable=True),
        sa.Column("redeemed_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["promo_code_id"], ["promo_codes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("promo_code_id", "user_ref", name="uq_promo_redemption_code_user"),
    )
    with op.batch_alter_table("promo_redemptions", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_promo_redemptions_promo_code_id"), ["promo_code_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_promo_redemptions_user_ref"), ["user_ref"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("promo_redemptions", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_promo_redemptions_user_ref"))
        batch_op.drop_index(batch_op.f("ix_promo_redemptions_promo_code_id"))

    op.drop_table("promo_redemptions")
    with op.batch_alter_table("promo_codes", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_promo_codes_content_id"))
        batch_op.drop_index(batch_op.f("ix_promo_codes_code"))

    op.drop_table("promo_codes")
