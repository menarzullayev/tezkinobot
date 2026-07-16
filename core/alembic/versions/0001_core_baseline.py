"""core baseline — 9 IN jadval + media enum TYPE'lar + FTS funksional GIN indeks (ADR-003 DoD).

Bu baseline QO'LDA yozilgan (autogenerate emas), chunki: (1) enum type'lar `create_type=False` — CREATE/DROP
TYPE migratsiya zimmasida; (2) `ix_mediacontent_fts` funksional GIN indeks (`to_tsvector`) autogenerate'da
chiqmaydi. `downgrade()` to'liq teskari (CONSTITUTION §4): indeks + jadvallar + TYPE'lar drop qilinadi.

Revision ID: 0001_core_baseline
Revises:
"""

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001_core_baseline"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _enum_types(is_postgres: bool):
    """Dialect-aware media enum turlari (ADR-005 / DB-flexible).

    Postgres: native ENUM type (`create_type=False` — baseline CREATE/DROP TYPE egallaydi, model bilan mos).
    SQLite/MySQL: `native_enum=False` -> VARCHAR + CHECK (model'ning shu dialektlardagi holatiga mos).
    """
    mct: sa.Enum
    mft: sa.Enum
    if is_postgres:
        mct = postgresql.ENUM(
            "movie", "series", "cartoon", "mediacontent", name="media_content_type_enum", create_type=False
        )
        mft = postgresql.ENUM("video", "document", "photo", name="movie_file_type_enum", create_type=False)
    else:
        mct = sa.Enum("movie", "series", "cartoon", "mediacontent", name="media_content_type_enum", native_enum=False)
        mft = sa.Enum("video", "document", "photo", name="movie_file_type_enum", native_enum=False)
    return mct, mft


def _audit_columns() -> list:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
    ]


def _audit_fks() -> list:
    return [
        sa.ForeignKeyConstraint(["created_by"], ["users.telegram_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.telegram_id"], ondelete="SET NULL"),
    ]


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    mct, mft = _enum_types(is_pg)
    if is_pg:
        mct.create(bind, checkfirst=True)
        mft.create(bind, checkfirst=True)

    # users (self-ref audit FK)
    op.create_table(
        "users",
        sa.Column("telegram_id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("first_name", sa.String(255), nullable=True),
        sa.Column("last_name", sa.String(255), nullable=True),
        sa.Column("username", sa.String(32), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=False),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("telegram_id"),
        *_audit_fks(),
    )
    op.create_index("ix_users_username", "users", ["username"])

    # mediacontent (polimorfik asos) + FTS funksional GIN indeks
    op.create_table(
        "mediacontent",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("content_type", mct, nullable=False),
        sa.Column("numeric_id", sa.Integer(), nullable=False),
        sa.Column("custom_code", sa.String(50), nullable=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("telegram_file_id", sa.String(255), nullable=True),
        sa.Column("file_type", mft, nullable=True),
        sa.Column("rating", sa.Float(), nullable=True),
        sa.Column("views_count", sa.Integer(), nullable=False),
        sa.Column("genre", sa.String(100), nullable=True),
        sa.Column("release_year", sa.Integer(), nullable=True),
        sa.Column("country", sa.String(100), nullable=True),
        sa.Column("thumbnail_file_id", sa.String(255), nullable=True),
        sa.Column("properties", sa.JSON(), nullable=True),
        sa.Column("language", sa.String(50), nullable=False),
        sa.Column("is_published", sa.Boolean(), nullable=False),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        *_audit_fks(),
        sa.UniqueConstraint("numeric_id", name="uq_mediacontent_numeric_id"),
        sa.UniqueConstraint("custom_code", name="uq_mediacontent_custom_code"),
    )
    op.create_index("ix_mediacontent_numeric_id", "mediacontent", ["numeric_id"])
    op.create_index("ix_mediacontent_custom_code", "mediacontent", ["custom_code"])
    # FTS funksional GIN indeks — FAQAT Postgres (autogenerate chiqarmaydi; boshqa dialektda find ILIKE'ga o'tadi).
    if is_pg:
        op.create_index(
            "ix_mediacontent_fts",
            "mediacontent",
            [sa.text("to_tsvector('pg_catalog.english', title || ' ' || coalesce(description, ''))")],
            postgresql_using="gin",
        )

    # polimorfik voris jadvallar (joined-table)
    op.create_table(
        "movies",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["id"], ["mediacontent.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "series",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("season_count", sa.Integer(), nullable=True),
        sa.Column("episode_count", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["id"], ["mediacontent.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "cartoons",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("is_animated_series", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["id"], ["mediacontent.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )

    # media_files (watch stream manbasi)
    op.create_table(
        "media_files",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("telegram_file_id", sa.String(255), nullable=False),
        sa.Column("file_type", mft, nullable=False),
        sa.Column("file_size", sa.BigInteger(), nullable=True),
        sa.Column("file_name", sa.String(255), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("mediacontent_id", sa.Integer(), nullable=True),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["mediacontent_id"], ["mediacontent.id"], ondelete="SET NULL"),
        *_audit_fks(),
        sa.UniqueConstraint("telegram_file_id", name="uq_media_files_telegram_file_id"),
    )
    op.create_index("ix_media_files_mediacontent_id", "media_files", ["mediacontent_id"])

    # episodes (watch)
    op.create_table(
        "episodes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("series_content_id", sa.Integer(), nullable=False),
        sa.Column("season_number", sa.Integer(), nullable=False),
        sa.Column("episode_number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("telegram_file_id", sa.String(255), nullable=False),
        sa.Column("file_type", mft, nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["series_content_id"], ["mediacontent.id"], ondelete="CASCADE"),
        *_audit_fks(),
        sa.UniqueConstraint(
            "series_content_id", "season_number", "episode_number", name="uq_series_season_episode_number"
        ),
    )
    op.create_index("ix_episodes_series_content_id", "episodes", ["series_content_id"])

    # favorites (net-new)
    op.create_table(
        "favorites",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("mediacontent_id", sa.Integer(), nullable=False),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_telegram_id"], ["users.telegram_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["mediacontent_id"], ["mediacontent.id"], ondelete="CASCADE"),
        *_audit_fks(),
        sa.UniqueConstraint("user_telegram_id", "mediacontent_id", name="uq_favorite_user_content"),
    )
    op.create_index("ix_favorites_user_telegram_id", "favorites", ["user_telegram_id"])
    op.create_index("ix_favorites_mediacontent_id", "favorites", ["mediacontent_id"])

    # resume (net-new)
    op.create_table(
        "resume",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("mediacontent_id", sa.Integer(), nullable=False),
        sa.Column("episode_id", sa.Integer(), nullable=True),
        sa.Column("position_seconds", sa.Integer(), nullable=False),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_telegram_id"], ["users.telegram_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["mediacontent_id"], ["mediacontent.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["episode_id"], ["episodes.id"], ondelete="CASCADE"),
        *_audit_fks(),
        sa.UniqueConstraint("user_telegram_id", "mediacontent_id", "episode_id", name="uq_resume_user_content_episode"),
    )
    op.create_index("ix_resume_user_telegram_id", "resume", ["user_telegram_id"])
    op.create_index("ix_resume_mediacontent_id", "resume", ["mediacontent_id"])


def downgrade() -> None:
    op.drop_table("resume")
    op.drop_table("favorites")
    op.drop_table("episodes")
    op.drop_table("media_files")
    op.drop_table("cartoons")
    op.drop_table("series")
    op.drop_table("movies")
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    if is_pg:
        op.drop_index("ix_mediacontent_fts", table_name="mediacontent", postgresql_using="gin")
    op.drop_table("mediacontent")
    op.drop_table("users")

    # Enum TYPE'larni drop qilish (Postgres; §4 round-trip — aks holda re-upgrade 'type already exists' bilan sinadi).
    if is_pg:
        mct, mft = _enum_types(is_pg)
        mft.drop(bind, checkfirst=True)
        mct.drop(bind, checkfirst=True)
