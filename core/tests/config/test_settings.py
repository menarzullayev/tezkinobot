def test_settings_has_db_and_i18n() -> None:
    from core.config.settings import settings

    assert settings.DB_URL  # conftest env
    assert settings.SUPPORTED_LANGUAGES == ["uz", "ru", "en"]
    assert settings.DEFAULT_LANGUAGE == "uz"
    assert settings.MAX_PAGE_LIMIT >= 1


def test_settings_excludes_transport_config() -> None:
    from core.config.settings import Settings

    field_names = set(Settings.model_fields)
    for forbidden in ("BOT_TOKEN", "WEBHOOK_PATH", "SENTRY_DSN", "SCHEDULER_TIMEZONE", "ADMIN_IDS"):
        assert forbidden not in field_names, (
            f"transport config {forbidden} leaked into core settings"
        )
