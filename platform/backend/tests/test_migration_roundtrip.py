"""Platform alembic up -> down -> up round-trip on SQLite (H4 migration governance; reversibility gate).

Runs the REAL platform migration against a temp SQLite DB in a subprocess (fresh interpreter picks up
DATABASE_URL). The baseline is dialect-portable (no enum/FTS), so it round-trips on SQLite; on Postgres the
same gate runs in CI. Proves the platform schema is versioned + reversible (was create_all only).
"""

import os
import pathlib
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
ALEMBIC_INI = REPO_ROOT / "platform" / "backend" / "alembic.ini"


def _alembic(args, db_url):
    env = {**os.environ, "DATABASE_URL": db_url}
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", "alembic", "-c", str(ALEMBIC_INI), *args],
        check=False,
        capture_output=True,
        text=True,
        env=env,
        cwd=str(REPO_ROOT),
    )


def test_platform_alembic_roundtrip_sqlite(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'roundtrip.db'}"
    for args in (["upgrade", "head"], ["downgrade", "base"], ["upgrade", "head"]):
        result = _alembic(args, db_url)
        assert result.returncode == 0, f"alembic {' '.join(args)} failed:\n{result.stderr}"


def test_platform_alembic_no_drift_sqlite(tmp_path):
    """`alembic check` after upgrade head must report NO pending autogenerate ops — i.e. the migration chain and
    the ORM models (incl. ADR-013 `source_type`/`stream_url`) are in sync. Guards against a hand-written migration
    drifting from the model definition."""
    db_url = f"sqlite:///{tmp_path / 'drift.db'}"
    up = _alembic(["upgrade", "head"], db_url)
    assert up.returncode == 0, f"alembic upgrade head failed:\n{up.stderr}"
    check = _alembic(["check"], db_url)
    assert check.returncode == 0, f"alembic check found model/migration drift:\n{check.stdout}\n{check.stderr}"
