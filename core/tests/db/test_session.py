def test_get_db_url_contains_dbname() -> None:
    from core.db.session import get_db_url

    assert "tezkino_test" in get_db_url()


def test_engine_is_lazy() -> None:
    """Importing the session module must NOT create the engine (no DB driver import at import-time)."""
    from core.db import session as s

    assert s._engine is None
    assert callable(s.get_engine)
    assert callable(s.get_sessionmaker)
    assert callable(s.get_async_session)
