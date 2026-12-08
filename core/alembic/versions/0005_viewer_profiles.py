"""viewer_profiles + favorites/resume profile_id scoping.

Creates household named profiles, users.active_profile_id, and scopes favorites/resume
by profile_id. Existing rows are backfilled onto a per-user default profile.

Revision ID: 0005_viewer_profiles
Revises: 0004_content_codes
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005_viewer_profiles"
down_revision: str | None = "0004_content_codes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "viewer_profiles",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("owner_telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("name_key", sa.String(length=64), nullable=False),
        sa.Column("color", sa.String(length=16), nullable=False, server_default="#c96442"),
        sa.Column("is_kids", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(["owner_telegram_id"], ["users.telegram_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.telegram_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.telegram_id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_telegram_id", "name_key", name="uq_viewer_profile_owner_name"),
        comment="Household named profiles (favorites/resume scoped per profile)",
    )
    op.create_index(
        "ix_viewer_profiles_owner_telegram_id", "viewer_profiles", ["owner_telegram_id"]
    )

    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("active_profile_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_users_active_profile_id",
            "viewer_profiles",
            ["active_profile_id"],
            ["id"],
            ondelete="SET NULL",
        )

    with op.batch_alter_table("favorites") as batch:
        batch.add_column(sa.Column("profile_id", sa.Integer(), nullable=True))
        batch.drop_constraint("uq_favorite_user_content", type_="unique")

    with op.batch_alter_table("resume") as batch:
        batch.add_column(sa.Column("profile_id", sa.Integer(), nullable=True))
        batch.drop_constraint("uq_resume_user_content_episode", type_="unique")

    conn = op.get_bind()
    # Users who already have library rows (or any user row) get a default profile; attach orphan rows.
    owner_ids = {
        row[0]
        for row in conn.execute(
            sa.text(
                """
                SELECT telegram_id FROM users
                UNION
                SELECT user_telegram_id FROM favorites
                UNION
                SELECT user_telegram_id FROM resume
                """
            )
        ).fetchall()
        if row[0] is not None
    }
    for tid in owner_ids:
        # Ensure user row exists (favorites/resume FK historically required it, but be safe).
        conn.execute(
            sa.text(
                """
                INSERT INTO users (telegram_id, is_active, last_activity_at, created_at, updated_at)
                SELECT :tid, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
                WHERE NOT EXISTS (SELECT 1 FROM users WHERE telegram_id = :tid)
                """
            ),
            {"tid": tid},
        )
        name_row = conn.execute(
            sa.text("SELECT first_name FROM users WHERE telegram_id = :tid"),
            {"tid": tid},
        ).fetchone()
        display = (name_row[0] if name_row and name_row[0] else None) or "Profil 1"
        name_key = display.strip().lower()[:64] or "profil 1"
        conn.execute(
            sa.text(
                """
                INSERT INTO viewer_profiles
                    (owner_telegram_id, name, name_key, color, is_kids, created_at, updated_at)
                VALUES
                    (:tid, :name, :name_key, '#c96442', :is_kids, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                """
            ),
            {"tid": tid, "name": display[:64], "name_key": name_key, "is_kids": False},
        )
        pid = conn.execute(
            sa.text(
                "SELECT id FROM viewer_profiles WHERE owner_telegram_id = :tid ORDER BY id ASC LIMIT 1"
            ),
            {"tid": tid},
        ).scalar()
        conn.execute(
            sa.text("UPDATE users SET active_profile_id = :pid WHERE telegram_id = :tid"),
            {"pid": pid, "tid": tid},
        )
        conn.execute(
            sa.text(
                "UPDATE favorites SET profile_id = :pid WHERE user_telegram_id = :tid AND profile_id IS NULL"
            ),
            {"pid": pid, "tid": tid},
        )
        conn.execute(
            sa.text(
                "UPDATE resume SET profile_id = :pid WHERE user_telegram_id = :tid AND profile_id IS NULL"
            ),
            {"pid": pid, "tid": tid},
        )

    with op.batch_alter_table("favorites") as batch:
        batch.alter_column("profile_id", existing_type=sa.Integer(), nullable=False)
        batch.create_foreign_key(
            "fk_favorites_profile_id",
            "viewer_profiles",
            ["profile_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch.create_unique_constraint(
            "uq_favorite_user_profile_content",
            ["user_telegram_id", "profile_id", "mediacontent_id"],
        )
        batch.create_index("ix_favorites_profile_id", ["profile_id"])

    with op.batch_alter_table("resume") as batch:
        batch.alter_column("profile_id", existing_type=sa.Integer(), nullable=False)
        batch.create_foreign_key(
            "fk_resume_profile_id",
            "viewer_profiles",
            ["profile_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch.create_unique_constraint(
            "uq_resume_user_profile_content_episode",
            ["user_telegram_id", "profile_id", "mediacontent_id", "episode_id"],
        )
        batch.create_index("ix_resume_profile_id", ["profile_id"])


def downgrade() -> None:
    with op.batch_alter_table("resume") as batch:
        batch.drop_index("ix_resume_profile_id")
        batch.drop_constraint("uq_resume_user_profile_content_episode", type_="unique")
        batch.drop_constraint("fk_resume_profile_id", type_="foreignkey")
        batch.drop_column("profile_id")
        batch.create_unique_constraint(
            "uq_resume_user_content_episode",
            ["user_telegram_id", "mediacontent_id", "episode_id"],
        )

    with op.batch_alter_table("favorites") as batch:
        batch.drop_index("ix_favorites_profile_id")
        batch.drop_constraint("uq_favorite_user_profile_content", type_="unique")
        batch.drop_constraint("fk_favorites_profile_id", type_="foreignkey")
        batch.drop_column("profile_id")
        batch.create_unique_constraint(
            "uq_favorite_user_content", ["user_telegram_id", "mediacontent_id"]
        )

    with op.batch_alter_table("users") as batch:
        batch.drop_constraint("fk_users_active_profile_id", type_="foreignkey")
        batch.drop_column("active_profile_id")

    op.drop_index("ix_viewer_profiles_owner_telegram_id", table_name="viewer_profiles")
    op.drop_table("viewer_profiles")
