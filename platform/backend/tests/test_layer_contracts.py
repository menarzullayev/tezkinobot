"""Layer contracts (L3-2): the [tool.importlinter] table in pyproject.toml is the source of truth.

1. The real project passes `lint-imports --no-cache` (the same command CI runs).
2. The contract names read from the real table are the expected set, so a silently deleted contract fails here.
3. Every forbidden contract in the real table is enforced: a throwaway project built from that contract, with one
   deliberate violating import, makes lint-imports fail; the same project without the violation passes.
"""

import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest

BACKEND = Path(__file__).resolve().parents[1]
PYPROJECT = BACKEND / "pyproject.toml"
EXPECTED_CONTRACTS = {
    "Infrastructure does not depend on presentation",
    "Infrastructure does not depend on the composition root",
    "Presentation does not depend on the composition root",
    "Identity auth domain depends on no outer layer",
    "Identity auth does not depend on presentation or the composition root",
    "Access entitlement domain depends on no outer layer",
    "Access application depends on no infrastructure, presentation or composition",
    "Access entitlement does not depend on presentation or the composition root",
    "Notifications domain depends on no outer layer",
    "Notifications infrastructure does not depend on presentation or the composition root",
    "Library infrastructure does not depend on presentation or the composition root",
    "Catalog does not depend on the composition root",
    "Storage does not depend on the composition root",
}


def _table() -> dict[str, Any]:
    data = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    table: dict[str, Any] = data["tool"]["importlinter"]
    return table


def _forbidden_contracts() -> list[dict[str, Any]]:
    return [c for c in _table()["contracts"] if c["type"] == "forbidden"]


_LINT_IMPORTS = (
    "import sys; sys.argv = ['lint-imports', '--no-cache']; "
    "from importlinter.cli import lint_imports_command; lint_imports_command()"
)


def _lint(cwd: Path) -> tuple[int, str]:
    """Run import-linter in a fresh interpreter (the same `lint-imports --no-cache` CI runs).

    A subprocess keeps each throwaway project isolated: an in-process run would see the packages already imported
    by earlier tests and could miss a violation.
    """
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", _LINT_IMPORTS],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode, result.stdout + result.stderr


def _write_project(root: Path, contract: dict[str, Any], *, violate: bool) -> None:
    """A minimal project: one contract from the real table, each module a plain module file app/<dotted>.py."""
    source = contract["source_modules"][0]
    forbidden = contract["forbidden_modules"][0]
    app_dir = root / "app"
    app_dir.mkdir(parents=True)
    (app_dir / "__init__.py").write_text("", encoding="utf-8")
    config = (
        "[tool.importlinter]\n"
        'root_packages = ["app"]\n\n'
        "[[tool.importlinter.contracts]]\n"
        f'name = "{contract["name"]}"\n'
        'type = "forbidden"\n'
        f'source_modules = ["{source}"]\n'
        f'forbidden_modules = ["{forbidden}"]\n'
    )
    (root / "pyproject.toml").write_text(config, encoding="utf-8")
    for dotted in (source, forbidden):
        parts = dotted.split(".")
        for depth in range(1, len(parts)):  # every package on the way down needs an __init__.py
            package = root / Path(*parts[:depth])
            package.mkdir(parents=True, exist_ok=True)
            (package / "__init__.py").write_text("", encoding="utf-8")
        (root / Path(*parts)).with_suffix(".py").write_text("", encoding="utf-8")
    if violate:
        src_file = (root / Path(*source.split("."))).with_suffix(".py")
        src_file.write_text(f"import {forbidden}\n", encoding="utf-8")


def test_real_project_passes_lint_imports() -> None:
    code, output = _lint(BACKEND)
    assert code == 0, output


def test_contract_names_match_the_expected_set() -> None:
    names = {c["name"] for c in _table()["contracts"]}
    assert names == EXPECTED_CONTRACTS


@pytest.mark.parametrize("contract", _forbidden_contracts(), ids=lambda c: str(c["name"]))
def test_each_forbidden_contract_is_enforced(contract: dict[str, Any], tmp_path: Path) -> None:
    clean = tmp_path / "clean"
    _write_project(clean, contract, violate=False)
    code, output = _lint(clean)
    assert code == 0, "control project without the violation must pass: " + output

    broken = tmp_path / "broken"
    _write_project(broken, contract, violate=True)
    code, output = _lint(broken)
    assert code != 0, "a deliberate violation must break the contract"
    assert "BROKEN" in output
