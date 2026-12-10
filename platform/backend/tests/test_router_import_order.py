"""Every API module imports on its own, in a fresh interpreter, so the import order cannot matter.

Before the routers were moved out of app/presentation/api/__init__.py, importing the storage folders router first
failed with a circular import (folders -> deps.auth_deps -> the package __init__ -> folders).
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parents[1]

MODULES = [
    "app.main",
    "app.presentation.api.routers",
    "app.presentation.api.deps.auth_deps",
    "app.presentation.api.deps.admin_auth",
    "app.presentation.api.deps.viewer_resolve",
    "app.presentation.api.auth",
    "app.presentation.api.complaints",
    "app.presentation.api.engagement",
    "app.presentation.api.me",
    "app.presentation.api.promo_admin",
    "app.presentation.api.public_stream",
    "app.presentation.api.streaming",
    "app.presentation.api.tv",
    "app.modules.catalog.presentation.catalog",
    "app.modules.catalog.presentation.admin_catalog",
    "app.modules.notifications.presentation.admin_notify",
    "app.modules.storage.presentation.files",
    "app.modules.storage.presentation.folders",
]


def _env() -> dict[str, str]:
    env = dict(os.environ)
    paths = [str(REPO / "core" / "src"), str(REPO), str(BACKEND)]
    env["PYTHONPATH"] = os.pathsep.join(paths)
    return env


@pytest.mark.parametrize("module", MODULES)
def test_module_imports_alone_in_a_fresh_interpreter(module: str) -> None:
    # S603: argv is fixed here; only module names from the MODULES list are passed.
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", f"import {module}"],
        cwd=BACKEND,
        env=_env(),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]
