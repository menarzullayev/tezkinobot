"""Folder endpoint logic (audit C + D), calling the route coroutines directly with an in-memory DB.

C: delete_folder(move_files_to=X) must reparent files in SUBFOLDERS to X too (not orphan them to root).
D: file_count must be the DIRECT count in every endpoint (update_folder previously used a recursive count).
"""

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.infrastructure.database import Base
from app.infrastructure.models import File, Folder, User
from app.modules.storage.presentation.folders import batch_delete_folders, delete_folder, get_folder, update_folder
from app.modules.storage.presentation.schemas import FolderUpdate


def _sessionmaker():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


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


async def _flow_reparent():
    engine, Session = _sessionmaker()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with Session() as db:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        target = Folder(user_id=1, name="Target")
        a = Folder(user_id=1, name="A")
        db.add_all([target, a])
        await db.flush()
        b = Folder(user_id=1, name="B", parent_id=a.id)  # nested under A
        db.add(b)
        await db.flush()
        g = _file(1, a.id, "g", 1)  # direct file in A
        f = _file(1, b.id, "f", 2)  # nested file in B
        db.add_all([g, f])
        await db.commit()

        # C: delete A, move files to Target — BOTH direct (g) and nested (f) must land in Target, not root
        await delete_folder(a.id, move_files_to=target.id, db=db, current_user=user)
        await db.refresh(g)
        await db.refresh(f)
        assert g.folder_id == target.id, f"direct file: {g.folder_id}"
        assert f.folder_id == target.id, f"nested file should move to target, not root: {f.folder_id}"
    await engine.dispose()


async def _flow_file_count_consistent():
    engine, Session = _sessionmaker()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with Session() as db:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        a = Folder(user_id=1, name="A")
        db.add(a)
        await db.flush()
        b = Folder(user_id=1, name="B", parent_id=a.id)
        db.add(b)
        await db.flush()
        db.add_all([_file(1, a.id, "d1", 1), _file(1, a.id, "d2", 2), _file(1, b.id, "nested", 3)])
        await db.commit()

        # D: update_folder and get_folder must agree — DIRECT count (2), not recursive (3)
        updated = await update_folder(a.id, FolderUpdate(name="A2"), db=db, current_user=user)
        fetched = await get_folder(a.id, db=db, current_user=user)
        assert updated.file_count == 2, f"update_folder direct count: {updated.file_count}"
        assert fetched.file_count == 2, f"get_folder direct count: {fetched.file_count}"
    await engine.dispose()


async def _flow_delete_to_root_preserves_files():
    """Bug 1: delete a folder with move-to-root (move_files_to=0) — files must SURVIVE at root, not be deleted."""
    engine, Session = _sessionmaker()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with Session() as db:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        a = Folder(user_id=1, name="A")
        db.add(a)
        await db.flush()
        b = Folder(user_id=1, name="B", parent_id=a.id)  # nested subfolder
        db.add(b)
        await db.flush()
        direct = _file(1, a.id, "direct", 1)
        nested = _file(1, b.id, "nested", 2)
        db.add_all([direct, nested])
        await db.commit()
        direct_id, nested_id = direct.id, nested.id

        # Single-folder delete with move-to-root (0 -> None). Files must be reparented, NOT destroyed.
        await delete_folder(a.id, move_files_to=0, db=db, current_user=user)

        from sqlalchemy import select

        from app.infrastructure.models import File as FileModel

        survivors = (
            (await db.execute(select(FileModel).where(FileModel.id.in_([direct_id, nested_id])))).scalars().all()
        )
        assert len(survivors) == 2, f"both files must survive delete-to-root, found {len(survivors)}"
        assert all(s.folder_id is None for s in survivors), f"files must be at root: {[s.folder_id for s in survivors]}"
    await engine.dispose()


async def _flow_batch_delete_to_root_preserves_files():
    """Bug 1: batch folder delete with move-to-root must reparent files to root, not delete them."""
    engine, Session = _sessionmaker()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with Session() as db:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        a = Folder(user_id=1, name="A")
        c = Folder(user_id=1, name="C")
        db.add_all([a, c])
        await db.flush()
        b = Folder(user_id=1, name="B", parent_id=a.id)  # nested under A
        db.add(b)
        await db.flush()
        fa = _file(1, a.id, "fa", 1)
        fb = _file(1, b.id, "fb", 2)  # nested
        fc = _file(1, c.id, "fc", 3)
        db.add_all([fa, fb, fc])
        await db.commit()
        ids = [fa.id, fb.id, fc.id]

        await batch_delete_folders([a.id, c.id], move_files_to=0, db=db, current_user=user)

        from sqlalchemy import select

        from app.infrastructure.models import File as FileModel

        survivors = (await db.execute(select(FileModel).where(FileModel.id.in_(ids)))).scalars().all()
        assert len(survivors) == 3, f"all files must survive batch delete-to-root, found {len(survivors)}"
        assert all(s.folder_id is None for s in survivors), f"files must be at root: {[s.folder_id for s in survivors]}"
    await engine.dispose()


def test_delete_folder_reparents_nested_files_to_target():
    asyncio.run(_flow_reparent())


def test_delete_folder_to_root_preserves_files():
    asyncio.run(_flow_delete_to_root_preserves_files())


def test_batch_delete_folders_to_root_preserves_files():
    asyncio.run(_flow_batch_delete_to_root_preserves_files())


def test_file_count_is_direct_and_consistent():
    asyncio.run(_flow_file_count_consistent())
