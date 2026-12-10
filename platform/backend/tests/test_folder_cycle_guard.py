"""A folder must not be moved into its own subfolder (0007 storage, folder cycle fix).

Such a move makes a cycle in the parent chain. The descendant query uses UNION ALL, so on a cycle it never ends.
These tests fail on the code before the fix: the move succeeds, and the query runs until it is interrupted.
"""

import asyncio
import sqlite3
from collections.abc import Awaitable, Callable

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.presentation.api  # noqa: F401  package init first: direct import of the folders router hits an import cycle
from app.infrastructure.database import Base
from app.infrastructure.models import Folder, User
from app.modules.storage.infrastructure.folders import DESCENDANT_IDS_SQL
from app.modules.storage.presentation.folders import batch_move_folders, update_folder
from app.schemas import FolderUpdate


def _run_memory(flow: Callable[[AsyncSession], Awaitable[None]]) -> None:
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _main() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with session_factory() as db:
            await flow(db)
        await engine.dispose()

    asyncio.run(_main())


def test_descendant_query_ends_on_an_existing_cycle() -> None:
    """Run the real statement on a two-folder cycle. An interrupt after many steps means it did not end."""
    raw = sqlite3.connect(":memory:")
    raw.execute("CREATE TABLE folders (id INTEGER PRIMARY KEY, parent_id INTEGER)")
    raw.executemany("INSERT INTO folders (id, parent_id) VALUES (?, ?)", [(1, 2), (2, 1)])

    steps = [0]

    def stop_after_many_steps() -> int:
        steps[0] += 1
        return 1 if steps[0] > 200 else 0

    raw.set_progress_handler(stop_after_many_steps, 1000)
    rows = raw.execute(str(DESCENDANT_IDS_SQL), {"root_id": 1}).fetchall()
    assert sorted(r[0] for r in rows) == [1, 2]


def test_update_folder_into_own_subfolder_is_400_and_parent_is_unchanged() -> None:
    async def flow(db: AsyncSession) -> None:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        top = Folder(user_id=1, name="Top")
        db.add(top)
        await db.flush()
        sub = Folder(user_id=1, name="Sub", parent_id=top.id)
        db.add(sub)
        await db.commit()

        with pytest.raises(HTTPException) as exc:
            await update_folder(folder_id=top.id, update_data=FolderUpdate(parent_id=sub.id), db=db, current_user=user)
        assert (exc.value.status_code, exc.value.detail) == (400, "Cannot move a folder into its own subfolder")
        await db.refresh(top)
        assert top.parent_id is None

    _run_memory(flow)


def test_batch_move_into_own_subfolder_is_400_and_nothing_moves() -> None:
    async def flow(db: AsyncSession) -> None:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        top = Folder(user_id=1, name="Top")
        db.add(top)
        await db.flush()
        sub = Folder(user_id=1, name="Sub", parent_id=top.id)
        db.add(sub)
        await db.commit()

        with pytest.raises(HTTPException) as exc:
            await batch_move_folders({"ids": [top.id], "folder_id": sub.id}, db=db, current_user=user)
        assert (exc.value.status_code, exc.value.detail) == (400, "Cannot move a folder into its own subfolder")
        await db.refresh(top)
        assert top.parent_id is None

    _run_memory(flow)
