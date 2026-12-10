"""Every API module imports on its own, in a fresh interpreter, so the import order cannot matter.

Before the routers were moved out of app/presentation/api/__init__.py, importing the storage folders router first
failed with a circular import (folders -> deps.auth_deps -> the package __init__ -> folders).
"""

import importlib
import multiprocessing

import pytest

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


@pytest.mark.parametrize("module", MODULES)
def test_module_imports_alone_in_a_fresh_interpreter(module: str) -> None:
    # "spawn" starts a new interpreter with this one's sys.path; a failed import ends it with exit code 1.
    process = multiprocessing.get_context("spawn").Process(target=importlib.import_module, args=(module,))
    process.start()
    process.join(timeout=120)
    if process.is_alive():
        process.kill()
        process.join()
    assert process.exitcode == 0, f"{module} cannot be imported first (see the traceback above)"
