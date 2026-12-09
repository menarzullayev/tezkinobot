from core.constants.bridge_id import (
    BRIDGE_ID_PREFIX,
    format_bridge_id,
    is_bridge_id,
    normalize_bridge_id,
    parse_bridge_numeric_id,
)


def test_format_and_parse() -> None:
    assert format_bridge_id(18427) == "as-18427"
    assert parse_bridge_numeric_id("as-18427") == 18427


def test_legacy_compat() -> None:
    assert parse_bridge_numeric_id("am-10000") == 10000
    assert normalize_bridge_id("am-10000") == "as-10000"


def test_is_bridge_id() -> None:
    assert is_bridge_id("as-1")
    assert not is_bridge_id("tg-1")
    assert BRIDGE_ID_PREFIX == "as-"
