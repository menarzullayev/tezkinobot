from typing import cast

from sqlalchemy import Table


def test_user_table_and_pk() -> None:
    from core.db.models.user import User

    table = cast(Table, User.__table__)
    assert User.__tablename__ == "users"
    assert list(table.primary_key.columns.keys()) == ["telegram_id"]
    for col in ("first_name", "last_name", "username", "is_active", "last_activity_at"):
        assert col in table.columns


def test_user_excludes_out_domain() -> None:
    from core.db.models.user import User

    for forbidden in (
        "subscriptions",
        "transactions",
        "notifications",
        "feedbacks",
        "ratings",
        "preferences",
        "audit_logs",
        "user_activities",
        "search_history",
        "permission_level",
        "status",
        "referrer_id",
        "error_link_complaint_unix",
    ):
        assert not hasattr(User, forbidden), (
            f"OUT field/relationship {forbidden} leaked into core User"
        )
    assert not hasattr(User, "get_localized_text")
