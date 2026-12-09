def test_media_enums_present() -> None:
    from core.db.models.enums import MediaContentType, MovieFileType

    assert MediaContentType.MOVIE.value == "movie"
    assert MediaContentType.SERIES.value == "series"
    assert MediaContentType.CARTOON.value == "cartoon"
    assert MovieFileType.VIDEO.value == "video"
    assert MovieFileType.DOCUMENT.value == "document"


def test_non_goal_enums_absent() -> None:
    import core.db.models.enums as e

    for forbidden in (
        "ContentRating",
        "PaymentStatus",
        "NotificationType",
        "FeedbackStatus",
        "PermissionLevel",
        "LogType",
        "UserStatus",
    ):
        assert not hasattr(e, forbidden), f"non-goal enum {forbidden} leaked into core"
