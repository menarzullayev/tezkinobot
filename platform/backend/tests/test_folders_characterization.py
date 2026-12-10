"""Characterization of app/presentation/api/folders.py before it moves (0008.42, PR2a-2).

Pins the behaviour of the endpoints that the logic tests in test_folders_logic.py do not cover: list, create and
batch-move. Expected values come from the current code (characterization, not a spec).
"""

import asyncio
from collections.abc import Awaitable, Callable

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.infrastructure.database import Base
from app.infrastructure.models import File, Folder, User
from app.modules.storage.presentation.folders import batch_move_folders, create_folder, list_folders
from app.modules.storage.presentation.schemas import FolderCreate


def _sessionmaker():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def _run_with_db(flow: Callable[[AsyncSession], Awaitable[None]]) -> None:
    engine, session_factory = _sessionmaker()

    async def _main() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with session_factory() as db:
            await flow(db)

    asyncio.run(_main())


def _file(user_id: int, folder_id: int | None, name: str, msg: int) -> File:
    return File(
        user_id=user_id,
        folder_id=folder_id,
        file_id=f"fid-{name}",
        file_unique_id=f"uid-{name}",
        channel_message_id=msg,
        file_name=name,
        file_size=1,
        file_type="video",
    )


# ─────────────────────────── GET /folders ───────────────────────────


def test_list_folders_returns_root_folders_sorted_by_name_with_direct_file_counts() -> None:
    async def flow(db: AsyncSession) -> None:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        zeta = Folder(user_id=1, name="Zeta")
        alpha = Folder(user_id=1, name="Alpha")
        db.add_all([zeta, alpha])
        await db.flush()
        child = Folder(user_id=1, name="Child", parent_id=alpha.id)  # not a root folder
        db.add(child)
        await db.flush()
        db.add_all([_file(1, alpha.id, "a1", 1), _file(1, alpha.id, "a2", 2), _file(1, child.id, "c1", 3)])
        await db.commit()

        rows = await list_folders(parent_id=None, db=db, current_user=user)

        assert [r.name for r in rows] == ["Alpha", "Zeta"]
        counts = {r.name: r.file_count for r in rows}
        assert counts == {"Alpha": 2, "Zeta": 0}  # direct files only; the nested file is not counted here
        assert all(r.parent_id is None for r in rows)

    _run_with_db(flow)


def test_list_folders_with_parent_id_returns_only_direct_children() -> None:
    async def flow(db: AsyncSession) -> None:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        parent = Folder(user_id=1, name="P")
        db.add(parent)
        await db.flush()
        db.add_all(
            [
                Folder(user_id=1, name="Kid-b", parent_id=parent.id),
                Folder(user_id=1, name="Kid-a", parent_id=parent.id),
                Folder(user_id=1, name="Grandkid", parent_id=None),
            ]
        )
        await db.flush()
        grandkid = Folder(user_id=1, name="Deep", parent_id=parent.id)
        db.add(grandkid)
        await db.commit()

        rows = await list_folders(parent_id=parent.id, db=db, current_user=user)

        assert [r.name for r in rows] == ["Deep", "Kid-a", "Kid-b"]
        assert all(r.parent_id == parent.id for r in rows)

    _run_with_db(flow)


def test_list_folders_ignores_other_users_folders() -> None:
    async def flow(db: AsyncSession) -> None:
        me = User(id=1, telegram_id=100, username="me")
        other = User(id=2, telegram_id=200, username="other")
        db.add_all([me, other])
        db.add_all([Folder(user_id=2, name="Theirs"), Folder(user_id=1, name="Mine")])
        await db.commit()

        rows = await list_folders(parent_id=None, db=db, current_user=me)

        assert [r.name for r in rows] == ["Mine"]

    _run_with_db(flow)


# ─────────────────────────── POST /folders ───────────────────────────


def test_create_folder_at_root_returns_the_new_folder() -> None:
    async def flow(db: AsyncSession) -> None:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        await db.commit()

        created = await create_folder(FolderCreate(name="Filmlar", parent_id=None), db=db, current_user=user)

        assert created.name == "Filmlar"
        assert created.parent_id is None
        assert created.user_id == 1
        assert created.file_count == 0

    _run_with_db(flow)


def test_create_folder_duplicate_name_in_same_parent_is_400() -> None:
    async def flow(db: AsyncSession) -> None:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        db.add(Folder(user_id=1, name="Dup"))
        await db.commit()

        with pytest.raises(HTTPException) as exc:
            await create_folder(FolderCreate(name="Dup", parent_id=None), db=db, current_user=user)

        assert exc.value.status_code == 400
        assert exc.value.detail == "Folder with this name already exists"

    _run_with_db(flow)


def test_create_folder_with_missing_parent_is_404() -> None:
    async def flow(db: AsyncSession) -> None:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        await db.commit()

        with pytest.raises(HTTPException) as exc:
            await create_folder(FolderCreate(name="Orphan", parent_id=999), db=db, current_user=user)

        assert exc.value.status_code == 404
        assert exc.value.detail == "Parent folder not found"

    _run_with_db(flow)


# ─────────────────────────── POST /folders/batch-move ───────────────────────────


def test_batch_move_to_zero_moves_folders_to_root() -> None:
    async def flow(db: AsyncSession) -> None:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        target = Folder(user_id=1, name="Target")
        db.add(target)
        await db.flush()
        a = Folder(user_id=1, name="A", parent_id=target.id)
        db.add(a)
        await db.commit()

        await batch_move_folders({"ids": [a.id], "folder_id": 0}, db=db, current_user=user)

        await db.refresh(a)
        assert a.parent_id is None

    _run_with_db(flow)


def test_batch_move_into_one_of_the_moved_folders_is_400() -> None:
    async def flow(db: AsyncSession) -> None:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        a = Folder(user_id=1, name="A")
        db.add(a)
        await db.commit()

        with pytest.raises(HTTPException) as exc:
            await batch_move_folders({"ids": [a.id], "folder_id": a.id}, db=db, current_user=user)

        assert exc.value.status_code == 400
        assert exc.value.detail == "Cannot move a folder into itself"

    _run_with_db(flow)


def test_batch_move_to_unknown_target_is_404_and_moves_nothing() -> None:
    async def flow(db: AsyncSession) -> None:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        a = Folder(user_id=1, name="A")
        db.add(a)
        await db.commit()

        with pytest.raises(HTTPException) as exc:
            await batch_move_folders({"ids": [a.id], "folder_id": 999}, db=db, current_user=user)

        assert exc.value.status_code == 404
        assert exc.value.detail == "Target parent folder not found"
        await db.refresh(a)
        assert a.parent_id is None

    _run_with_db(flow)
