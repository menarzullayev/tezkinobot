"""Alembic up -> down -> up round-trip on SQLite (dialect-aware migration; CONSTITUTION §4 reversibility).

Runs the REAL alembic migration against a temp SQLite DB in a subprocess (fresh interpreter picks up DB_URL).
The dialect-aware baseline skips Postgres-only ops (enum TYPE, FTS GIN) on SQLite, so the round-trip passes
DB-agnostically. On Postgres the same gate runs in CI.
"""

import os
import pathlib
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _alembic(args: list[str], db_url: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "DB_URL": db_url}
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", "alembic", "-c", "core/alembic.ini", *args],
        check=False,
        capture_output=True,
        text=True,
        env=env,
        cwd=str(REPO_ROOT),
    )


def test_alembic_roundtrip_sqlite(tmp_path: pathlib.Path) -> None:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'roundtrip.db'}"
    for args in (["upgrade", "head"], ["downgrade", "base"], ["upgrade", "head"]):
        result = _alembic(args, db_url)
        assert result.returncode == 0, f"alembic {' '.join(args)} failed:\n{result.stderr}"
