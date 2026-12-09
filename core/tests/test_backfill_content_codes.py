"""Integration tests for scripts/backfill_content_codes.py (ADR-024 batch mint).

Covers happy-path backfill, idempotent re-run, dry-run (no writes), and verify mode.
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from core.db.models import Base, CodePlatform, ContentCode, MediaContent
from core.db.models.enums import MediaContentType
from core.db.queries import code_queries as cq

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "scripts" / "backfill_content_codes.py"


def _load_backfill_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("backfill_content_codes", _SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(_REPO))
    spec.loader.exec_module(mod)
    return mod


backfill = _load_backfill_module()


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    path = tmp_path / "core-test.db"
    return f"sqlite+aiosqlite:///{path}"


async def _seed_films(db_url: str, n: int) -> None:
    engine = create_async_engine(db_url, poolclass=StaticPool)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with Session() as db:
        for i in range(1, n + 1):
            db.add(
                MediaContent(
                    id=i,
                    content_type=MediaContentType.MOVIE,
                    numeric_id=900000 + i,
                    title=f"Film {i}",
                    is_published=True,
                )
            )
        await db.commit()
    await engine.dispose()


def test_backfill_dry_run_writes_nothing(db_url: Any) -> None:
    asyncio.run(_seed_films(db_url, 3))
    rc = asyncio.run(backfill._run(db_url, dry_run=True, batch=2))
    assert rc == 0

    async def _count() -> Any:
        engine = create_async_engine(db_url, poolclass=StaticPool)
        Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        async with Session() as db:
            n = int((await db.execute(select(func.count(ContentCode.id)))).scalar_one())
        await engine.dispose()
        return n

    assert asyncio.run(_count()) == 0


def test_backfill_mints_all_platforms_per_film(db_url: Any) -> None:
    asyncio.run(_seed_films(db_url, 4))
    asyncio.run(backfill._run(db_url, dry_run=False, batch=2))

    async def _check() -> Any:
        engine = create_async_engine(db_url, poolclass=StaticPool)
        Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        async with Session() as db:
            total = int((await db.execute(select(func.count(ContentCode.id)))).scalar_one())
            direct = await cq.direct_code(db, 1)
        await engine.dispose()
        return total, direct

    total, direct = asyncio.run(_check())
    assert total == 4 * len(CodePlatform)
    assert direct is not None and direct.isdigit()


def test_backfill_is_idempotent(db_url: Any) -> None:
    asyncio.run(_seed_films(db_url, 2))
    asyncio.run(backfill._run(db_url, dry_run=False, batch=10))

    async def _first_direct() -> Any:
        engine = create_async_engine(db_url, poolclass=StaticPool)
        Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        async with Session() as db:
            return await cq.direct_code(db, 1)

    first = asyncio.run(_first_direct())
    asyncio.run(backfill._run(db_url, dry_run=False, batch=10))

    async def _after() -> Any:
        engine = create_async_engine(db_url, poolclass=StaticPool)
        Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        async with Session() as db:
            second = await cq.direct_code(db, 1)
            total = int((await db.execute(select(func.count(ContentCode.id)))).scalar_one())
        await engine.dispose()
        return second, total

    second, total = asyncio.run(_after())
    assert first == second
    assert total == 2 * len(CodePlatform)


def test_verify_reports_complete_coverage(db_url: Any) -> None:
    asyncio.run(_seed_films(db_url, 1))
    asyncio.run(backfill._run(db_url, dry_run=False, batch=10))
    ok, missing = asyncio.run(backfill._verify_coverage(db_url))
    assert ok is True
    assert missing == 0


def test_verify_fails_when_slots_missing(db_url: Any) -> None:
    asyncio.run(_seed_films(db_url, 1))
    ok, missing = asyncio.run(backfill._verify_coverage(db_url))
    assert ok is False
    assert missing == len(CodePlatform)
