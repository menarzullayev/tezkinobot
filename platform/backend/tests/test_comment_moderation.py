from app.modules.library.domain.comment_moderation import normalize_comment_body, validate_comment_body


def test_normalize_collapses_whitespace():
    assert normalize_comment_body("  salom   dunyo  ") == "salom dunyo"


def test_too_short():
    assert validate_comment_body("a") == "too_short"


def test_ok():
    assert validate_comment_body("Zo‘r film edi.") is None


def test_blocklist():
    assert validate_comment_body("buy viagra now please") == "blocked"


def test_url_flood():
    assert validate_comment_body("http://a.com http://b.com http://c.com spam") == "blocked"
