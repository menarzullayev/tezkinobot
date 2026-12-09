"""
Tezkino Platform Backend Application.

`app` is loaded on first access, so `import app.infrastructure.logging_setup` (the CI logging smoke, and any tool that only
needs a submodule) does not start the whole FastAPI application.
"""

from typing import Any


def __getattr__(name: str) -> Any:
    if name == "app":
        from .main import app

        return app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["app"]
