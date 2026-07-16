def test_library_tables():
    from core.db.models.library import Favorite, ResumePosition

    assert Favorite.__tablename__ == "favorites"
    assert ResumePosition.__tablename__ == "resume"


def test_library_fks_to_core_users_and_content():
    from core.db.models.library import Favorite

    targets = {fk.target_fullname for col in Favorite.__table__.columns for fk in col.foreign_keys}
    assert "users.telegram_id" in targets
    assert "mediacontent.id" in targets


def test_configure_mappers_full_graph():
    """User <-> Favorite/ResumePosition back_populates must resolve across the full model graph."""
    from sqlalchemy.orm import configure_mappers

    import core.db.models.library  # noqa: F401
    import core.db.models.media  # noqa: F401
    import core.db.models.user  # noqa: F401

    configure_mappers()  # must not raise
