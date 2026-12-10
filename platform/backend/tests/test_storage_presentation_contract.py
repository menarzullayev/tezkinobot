"""Storage presentation calls no SQL itself: the statements live in app/modules/storage/infrastructure.

An AST check over app/modules/storage/presentation/*.py. Planted cases prove the check catches what it should.
"""

import ast
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
PRESENTATION = BACKEND / "app" / "modules" / "storage" / "presentation"
ALL_PRESENTATION = BACKEND / "app" / "presentation"
PLANTED_FIXTURE = BACKEND / "tests" / "fixtures" / "presentation_guard" / "planted_select.py"

SQL_CALL_NAMES = {"select", "update", "delete", "text"}
SQL_METHOD_NAMES = {"execute", "delete", "update"}
SESSION_NAMES = {"db", "session"}


def _is_sql_method(func: ast.Attribute) -> bool:
    """x.execute(...) always counts; x.delete/x.update count only on a session (router.delete, set.update do not)."""
    if func.attr == "execute":
        return True
    receiver = func.value
    return func.attr in SQL_METHOD_NAMES and isinstance(receiver, ast.Name) and receiver.id in SESSION_NAMES


def sql_calls(source: str) -> list[str]:
    """Calls that build or run SQL: select(...), update(...), delete(...), text(...), x.execute(...), x.delete(...)."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id in SQL_CALL_NAMES:
            found.append(f"{func.id}() at line {node.lineno}")
        elif isinstance(func, ast.Attribute) and _is_sql_method(func):
            found.append(f".{func.attr}() at line {node.lineno}")
    return found


PLANTED_VIOLATIONS = [
    "from sqlalchemy import select\nasync def f(db):\n    return select(File)\n",
    "async def f(db):\n    return await db.execute(q)\n",
    "from sqlalchemy import text\nasync def f():\n    return text('select 1')\n",
    "from sqlalchemy import delete\nasync def f():\n    return delete(File)\n",
    "from sqlalchemy import update\nasync def f():\n    return update(File)\n",
    "async def f(db, obj):\n    await db.delete(obj)\n",
]

PLANTED_CLEAN = [
    "from sqlalchemy.ext.asyncio import AsyncSession\nasync def f(db: AsyncSession):\n    await db.commit()\n",
    "from app.modules.storage.infrastructure import files as store\nasync def f(db):\n    return await store.own_file(db, 1, 2)\n",
    "async def f(db):\n    await db.rollback()\n    await db.refresh(obj)\n",
]


@pytest.mark.parametrize("source", PLANTED_VIOLATIONS)
def test_checker_flags_planted_sql_in_presentation(source: str) -> None:
    assert sql_calls(source), "the check must flag this planted statement"


@pytest.mark.parametrize("source", PLANTED_CLEAN)
def test_checker_passes_planted_clean_presentation(source: str) -> None:
    assert sql_calls(source) == []


def test_bot_file_manager_is_under_the_guard() -> None:
    assert (PRESENTATION / "filemanager.py") in sorted(PRESENTATION.glob("*.py"))


def test_storage_presentation_has_no_sql_calls() -> None:
    files = sorted(PRESENTATION.glob("*.py"))
    assert files, "storage presentation modules must exist"
    problems = {str(p.relative_to(BACKEND)): sql_calls(p.read_text(encoding="utf-8")) for p in files}
    assert {k: v for k, v in problems.items() if v} == {}


def _presentation_files() -> list[Path]:
    return sorted(p for p in ALL_PRESENTATION.rglob("*.py") if "__pycache__" not in p.parts)


def test_all_presentation_has_no_sql_calls() -> None:
    """Zero allowed: every SQL call in app/presentation lives in a module's infrastructure."""
    files = _presentation_files()
    assert ALL_PRESENTATION / "api" / "tv.py" in files, "the scan must reach the API routes"
    assert ALL_PRESENTATION / "bot" / "admin" / "panel.py" in files, "the scan must reach the bot admin"
    problems = {str(p.relative_to(BACKEND)): sql_calls(p.read_text(encoding="utf-8")) for p in files}
    assert {k: v for k, v in problems.items() if v} == {}


def test_planted_presentation_select_fails_the_guard() -> None:
    """Negative case: a presentation module with select() must be flagged by the same check."""
    source = PLANTED_FIXTURE.read_text(encoding="utf-8")
    flagged = sql_calls(source)
    assert flagged, "the planted select() in the fixture must be flagged"
    assert any(call.startswith("select()") for call in flagged)
