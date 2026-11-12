"""core DB/pagination/i18n konfiguratsiyasi — legacy god-config'dan ajratilgan subset (ADR-003 D1).

Transport config (BOT_TOKEN, WEBHOOK_*, SENTRY_DSN, SCHEDULER_*, broadcast, feedback) core'da YO'Q —
u `platform/backend` chetida qoladi. core faqat DB ulanishi, pagination va i18n'ni biladi.
"""

import json
from typing import Any

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """core sozlamalari — env yoki `.env` dan yuklanadi."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        validate_default=True,
        populate_by_name=True,
    )

    # --- Database ---
    DB_URL: str = Field(..., description="Ma'lumotlar bazasi ulanish URL (majburiy).")
    DB_HOST: str | None = None
    DB_PORT: int | None = None
    DB_USER: str | None = None
    DB_PASSWORD: SecretStr | None = None
    DB_NAME: str | None = None
    DB_SCHEMA_NAME: str | None = Field(None, description="Postgres schema nomi.")
    DB_POOL_SIZE: int = Field(10, ge=1)
    DB_MAX_OVERFLOW: int = Field(5, ge=0)
    DB_ECHO: bool = Field(False)
    DB_POOL_PRE_PING: bool = Field(True)
    DB_POOL_RECYCLE: int = Field(3600, ge=0)
    DB_ISOLATION_LEVEL: str | None = Field(None)

    # --- Pagination ---
    MAX_PAGE_LIMIT: int = Field(50, ge=1, description="Bir sahifadagi maksimal elementlar.")
    FILMS_PER_SEARCH_PAGE: int = Field(5, ge=1, description="Qidiruv sahifasidagi filmlar soni.")

    # --- i18n ---
    DEFAULT_LANGUAGE: str = Field("uz", description="Standart til.")
    SUPPORTED_LANGUAGES: list[str] = Field(default_factory=lambda: ["uz", "ru", "en"])

    # --- Operational ---
    APP_ENV: str = Field("development")
    DEBUG_MODE: bool = Field(True)

    @field_validator("SUPPORTED_LANGUAGES", mode="before")
    @classmethod
    def _parse_list_from_json_string(cls, v: str | list[Any]) -> list[Any]:
        """`SUPPORTED_LANGUAGES` env'da JSON string bo'lsa (masalan '[\"uz\",\"ru\"]') list'ga aylantiradi."""
        if isinstance(v, str):
            parsed = json.loads(v)
            if not isinstance(parsed, list):
                raise ValueError("SUPPORTED_LANGUAGES JSON list bo'lishi kerak.")  # noqa: TRY004 - pydantic only maps ValueError to a validation error
            return parsed
        return v


settings = Settings()  # type: ignore[call-arg]
