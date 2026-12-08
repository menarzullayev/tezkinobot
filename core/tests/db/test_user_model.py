def test_user_table_and_pk():
    from core.db.models.user import User

    assert User.__tablename__ == "users"
    assert list(User.__table__.primary_key.columns.keys()) == ["telegram_id"]
    for col in ("first_name", "last_name", "username", "is_active", "last_activity_at"):
        assert col in User.__table__.columns


def test_user_excludes_out_domain():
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
