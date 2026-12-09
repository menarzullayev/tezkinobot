"""Sprint 1.8 KPI: core aiogram/fastapi'siz import bo'ladi (ADR-001).

Yangi interpreter'da (subprocess) core'ning to'liq yuzasi import qilinadi va `sys.modules`'da
`aiogram`/`fastapi` yo'qligi tekshiriladi — test-suite kontaminatsiyasidan mustaqil.
"""

import os
import subprocess
import sys


def test_core_imports_without_transport() -> None:
    code = (
        "import core.config.settings, core.db.models, core.db.session, "
        "core.db.queries.media_queries, core.db.queries.episode_queries, "
        "core.db.queries.media_file_queries, core.schemas.content; "
        "import sys; "
        "assert 'aiogram' not in sys.modules, 'aiogram leaked into core'; "
        "assert 'fastapi' not in sys.modules, 'fastapi leaked into core'; "
        "print('IMPORT_PURE')"
    )
    env = {**os.environ, "DB_URL": "postgresql+asyncpg://t:t@localhost/t"}
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], check=False, capture_output=True, text=True, env=env
    )
    assert result.returncode == 0, f"core import failed:\n{result.stderr}"
    assert "IMPORT_PURE" in result.stdout
