"""Content-type query parsing: the same answers as before the enum lookup change."""

import pytest
from fastapi import HTTPException

from app.modules.catalog.presentation import admin_catalog, catalog
from core.db.models.enums import MediaContentType


@pytest.mark.parametrize("value", ["movie", "series", "cartoon"])
def test_browseable_types_parse(value: str) -> None:
    assert admin_catalog._parse_ct(value).value == value
    parsed = catalog._parse_content_type(value)
    assert parsed is not None and parsed.value == value


@pytest.mark.parametrize("value", ["mediacontent", "MOVIE", ""])
def test_unknown_or_base_types_are_400(value: str) -> None:
    with pytest.raises(HTTPException) as admin_err:
        admin_catalog._parse_ct(value)
    assert admin_err.value.status_code == 400
    with pytest.raises(HTTPException) as catalog_err:
        catalog._parse_content_type(value)
    assert catalog_err.value.status_code == 400


def test_none_is_none_on_catalog() -> None:
    assert catalog._parse_content_type(None) is None
    assert MediaContentType.from_value("movie") is MediaContentType.MOVIE
