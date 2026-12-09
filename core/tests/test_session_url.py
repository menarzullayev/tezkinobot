"""Regression for get_db_url() (audit finding A): DB_SCHEMA_NAME must not crash + must keep the password.

Pre-fix, `url_obj.query["options"] = ...` raised `TypeError: immutabledict object is immutable`, and even had
it worked, `str(url_obj)` would have masked the password to `***`. This asserts the schema search_path is
applied, the password survives, and the no-schema path is untouched.
"""

import pytest

from core.config.settings import settings
from core.db import session as s


def test_get_db_url_with_schema_no_crash_and_keeps_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "DB_URL", "postgresql+asyncpg://user:secretpw@host:5432/db")
    monkeypatch.setattr(settings, "DB_SCHEMA_NAME", "tezkino")
    url = s.get_db_url()
    assert "search_path" in url  # search_path option applied (=' url-encoded as %3D)
    assert "tezkino" in url
    assert "secretpw" in url  # password preserved, not masked to ***
    assert "&" not in url.split("options=")[-1]  # libpq options joined with space, not '&'


def test_get_db_url_without_schema_is_verbatim(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "DB_SCHEMA_NAME", None)
    monkeypatch.setattr(settings, "DB_URL", "sqlite+aiosqlite:///./data/core.db")
    assert s.get_db_url() == "sqlite+aiosqlite:///./data/core.db"
