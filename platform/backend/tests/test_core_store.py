"""Sprint 1.9 phase-1b: separate core store is configured + the bot identity-mirror is wired.

The mirror LOGIC (upsert into core.users) is proven end-to-end in test_core_identity.py; here we assert the
Strangler wiring is present and the core store is a real, dialect-flexible engine.
"""


def test_core_store_importable_and_dialect_flexible():
    from app.infrastructure import core_store

    assert core_store.core_engine.url.get_backend_name() in (
        "sqlite",
        "postgresql",
        "mysql",
    )
    assert callable(core_store.init_core_schema)


def test_bot_identity_mirror_is_wired():
    from app.modules.identity_auth.infrastructure import users as identity_users

    # get_or_create_user mirrors canonical identity to core.users via these symbols (phase-1b).
    assert hasattr(identity_users, "upsert_core_user")
    assert hasattr(identity_users, "core_async_session")
