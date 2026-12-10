"""Characterization of the folder endpoints not pinned yet (0007 storage PR, slice 1).

Covers tree, get, rename/move, delete with and without moving files. Expected values come from the current code
(characterization, not a spec). Run before and after the move to app/modules/storage: the assertions do not change.
"""

import asyncio
from collections.abc import Awaitable, Callable

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.infrastructure.database import Base
from app.infrastructure.models import File, Folder, User
from app.modules.storage.presentation.folders import delete_folder, get_folder, get_folder_tree, update_folder
from app.modules.storage.presentation.schemas import FolderUpdate


def _run_with_db(flow: Callable[[AsyncSession], Awaitable[None]]) -> None:
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _main() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with session_factory() as db:
            await flow(db)
        await engine.dispose()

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


# ─────────────────────────── GET /folders/tree ───────────────────────────


def test_folder_tree_nests_children_under_their_parent_with_direct_counts() -> None:
    async def flow(db: AsyncSession) -> None:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        alpha = Folder(user_id=1, name="Alpha")
        db.add(alpha)
        await db.flush()
        child = Folder(user_id=1, name="Child", parent_id=alpha.id)
        db.add(child)
        await db.flush()
        db.add_all([_file(1, alpha.id, "a1", 1), _file(1, child.id, "c1", 2)])
        await db.commit()

        roots = await get_folder_tree(db=db, current_user=user)

        assert [r["name"] for r in roots] == ["Alpha"]
        assert roots[0]["file_count"] == 1  # direct files only
        assert [c["name"] for c in roots[0]["children"]] == ["Child"]
        assert roots[0]["children"][0]["file_count"] == 1
        assert roots[0]["children"][0]["children"] == []

    _run_with_db(flow)


# ─────────────────────────── GET /folders/{id} ───────────────────────────


def test_get_folder_returns_direct_file_count_and_404_for_unknown_or_foreign() -> None:
    async def flow(db: AsyncSession) -> None:
        me = User(id=1, telegram_id=100, username="me")
        other = User(id=2, telegram_id=200, username="other")
        db.add_all([me, other])
        mine = Folder(user_id=1, name="Mine")
        theirs = Folder(user_id=2, name="Theirs")
        db.add_all([mine, theirs])
        await db.flush()
        db.add(_file(1, mine.id, "m1", 1))
        await db.commit()

        got = await get_folder(folder_id=mine.id, db=db, current_user=me)
        assert (got.name, got.file_count) == ("Mine", 1)

        for bad_id in (theirs.id, 999_999):
            with pytest.raises(HTTPException) as exc:
                await get_folder(folder_id=bad_id, db=db, current_user=me)
            assert exc.value.status_code == 404
            assert exc.value.detail == "Folder not found"

    _run_with_db(flow)


# ─────────────────────────── PATCH /folders/{id} ───────────────────────────


def test_update_folder_renames_and_reports_direct_file_count() -> None:
    async def flow(db: AsyncSession) -> None:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        folder = Folder(user_id=1, name="Old")
        db.add(folder)
        await db.flush()
        db.add(_file(1, folder.id, "f1", 1))
        await db.commit()

        res = await update_folder(folder_id=folder.id, update_data=FolderUpdate(name="New"), db=db, current_user=user)

        assert (res.name, res.file_count, res.parent_id) == ("New", 1, None)

    _run_with_db(flow)


def test_update_folder_move_into_itself_is_400_and_unknown_target_is_404() -> None:
    async def flow(db: AsyncSession) -> None:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        folder = Folder(user_id=1, name="F")
        db.add(folder)
        await db.commit()

        with pytest.raises(HTTPException) as self_move:
            await update_folder(
                folder_id=folder.id, update_data=FolderUpdate(parent_id=folder.id), db=db, current_user=user
            )
        assert (self_move.value.status_code, self_move.value.detail) == (400, "Cannot move folder into itself")

        with pytest.raises(HTTPException) as missing:
            await update_folder(
                folder_id=folder.id, update_data=FolderUpdate(parent_id=999_999), db=db, current_user=user
            )
        assert (missing.value.status_code, missing.value.detail) == (404, "Parent folder not found")

    _run_with_db(flow)


def test_update_folder_parent_zero_moves_to_root() -> None:
    async def flow(db: AsyncSession) -> None:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        parent = Folder(user_id=1, name="P")
        db.add(parent)
        await db.flush()
        child = Folder(user_id=1, name="C", parent_id=parent.id)
        db.add(child)
        await db.commit()

        res = await update_folder(folder_id=child.id, update_data=FolderUpdate(parent_id=0), db=db, current_user=user)

        assert res.parent_id is None

    _run_with_db(flow)


# ─────────────────────────── DELETE /folders/{id} ───────────────────────────


def test_delete_folder_with_move_to_root_keeps_nested_files_and_removes_the_folder() -> None:
    async def flow(db: AsyncSession) -> None:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        top = Folder(user_id=1, name="Top")
        db.add(top)
        await db.flush()
        sub = Folder(user_id=1, name="Sub", parent_id=top.id)
        db.add(sub)
        await db.flush()
        db.add_all([_file(1, top.id, "t1", 1), _file(1, sub.id, "s1", 2)])
        await db.commit()

        res = await delete_folder(folder_id=top.id, move_files_to=0, db=db, current_user=user)

        assert res == {"message": "Folder deleted successfully"}
        files = (await db.execute(File.__table__.select())).all()
        assert sorted(r.file_name for r in files) == ["s1", "t1"]
        assert all(r.folder_id is None for r in files)
        assert (await db.get(Folder, top.id)) is None

    _run_with_db(flow)


def test_delete_folder_without_move_deletes_files_from_telegram_and_db(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[list[int]] = []

    async def fake_delete(ids: list[int]) -> None:
        sent.append(list(ids))

    monkeypatch.setattr("app.modules.storage.presentation.folders.delete_from_storage_channel", fake_delete)

    async def flow(db: AsyncSession) -> None:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        folder = Folder(user_id=1, name="F")
        db.add(folder)
        await db.flush()
        db.add_all([_file(1, folder.id, "x1", 11), _file(1, folder.id, "x2", 12)])
        await db.commit()

        await delete_folder(folder_id=folder.id, move_files_to=None, db=db, current_user=user)

        assert sent == [[11, 12]]
        assert (await db.execute(File.__table__.select())).all() == []

    _run_with_db(flow)


def test_delete_folder_unknown_or_foreign_is_404() -> None:
    async def flow(db: AsyncSession) -> None:
        me = User(id=1, telegram_id=100, username="me")
        db.add(me)
        await db.commit()

        with pytest.raises(HTTPException) as exc:
            await delete_folder(folder_id=999_999, move_files_to=None, db=db, current_user=me)
        assert (exc.value.status_code, exc.value.detail) == (404, "Folder not found")

    _run_with_db(flow)
