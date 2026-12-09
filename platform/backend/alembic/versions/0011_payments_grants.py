"""payments — immutable Transaction ledger + EntitlementGrant gate-read source (ADR-018 build step 2).

Adds two platform-side tables:
  * transactions — one immutable row per provider payment event. UNIQUE(provider, provider_ref) is the
    idempotency key (a webhook replay can't insert twice). `user_ref`/`content_id` are loose numerics with NO
    cross-store FK (the film lives in the SEPARATE core store, ADR-004).
  * entitlement_grants — the single LIVE gate-read source. source_transaction_id FKs transactions.id (in-store
    provenance) and is UNIQUE (one grant per transaction — the apply_paid_transaction idempotency key). The
    composite index (user_ref, scope, content_id) serves the gate read. expires_at NULL = perpetual (PPV).

Booleans-free + no enum/FTS → dialect-portable: SQLite creates indexes via batch_alter_table, Postgres issues
plain DDL. All defaults are ORM-side (rows written via the ORM) → no server_default so `alembic check` sees no
drift. Reversible (drops grants first for the FK, then transactions). See `app.infrastructure.models.Transaction /
EntitlementGrant` + `app.entitlement_grants`.

Revision ID: 0011_payments_grants
Revises: 0010_notification_jobs
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011_payments_grants"
down_revision: str | None = "0010_notification_jobs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "transactions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_ref", sa.BigInteger(), nullable=False),
        sa.Column("provider", sa.String(length=16), nullable=False),
        sa.Column("provider_ref", sa.String(length=255), nullable=False),
        sa.Column("amount_minor", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False),
        sa.Column("content_id", sa.Integer(), nullable=True),
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider", "provider_ref", name="uq_transaction_provider_ref"),
    )
    with op.batch_alter_table("transactions", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_transactions_user_ref"), ["user_ref"], unique=False)

    op.create_table(
        "entitlement_grants",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_ref", sa.BigInteger(), nullable=False),
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("content_id", sa.Integer(), nullable=True),
        sa.Column("source_transaction_id", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["source_transaction_id"], ["transactions.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_transaction_id", name="uq_grant_source_transaction"),
    )
    with op.batch_alter_table("entitlement_grants", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_entitlement_grants_user_ref"), ["user_ref"], unique=False)
        batch_op.create_index("ix_grant_user_scope_content", ["user_ref", "scope", "content_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("entitlement_grants", schema=None) as batch_op:
        batch_op.drop_index("ix_grant_user_scope_content")
        batch_op.drop_index(batch_op.f("ix_entitlement_grants_user_ref"))
    op.drop_table("entitlement_grants")

    with op.batch_alter_table("transactions", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_transactions_user_ref"))
    op.drop_table("transactions")
