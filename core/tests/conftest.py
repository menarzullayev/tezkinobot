import os

# core.config (pydantic-settings) requires DB_* at import time. Provide test values
# so `core.config.settings` loads under pytest WITHOUT a real database or driver.
os.environ.setdefault("DB_URL", "postgresql+asyncpg://tezkino:tezkino@localhost:5432/tezkino_test")
os.environ.setdefault("APP_ENV", "development")
