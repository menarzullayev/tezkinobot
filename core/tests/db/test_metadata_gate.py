"""ADR-003 DoD gate: core.metadata aynan IN_TABLES, va configure_mappers toza."""

IN_TABLES = {
    "mediacontent",
    "movies",
    "series",
    "cartoons",
    "media_files",
    "episodes",
    "users",
    "favorites",
    "resume",
    "content_codes",  # ADR-024: reel-funnel per-platform film codes
    "viewer_profiles",  # household named profiles (favorites/resume scoped)
    "content_votes",
    "content_comments",
    "comment_reports",
}


def test_metadata_equals_in_tables() -> None:
    import core.db.models  # noqa: F401  — full barrel import
    from core.db.models.base import Base

    assert set(Base.metadata.tables) == IN_TABLES, (
        f"core metadata != IN_TABLES; diff={set(Base.metadata.tables) ^ IN_TABLES}"
    )


def test_configure_mappers_passes() -> None:
    from sqlalchemy.orm import configure_mappers

    import core.db.models  # noqa: F401

    configure_mappers()
