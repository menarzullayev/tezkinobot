"""File endpoint logic (Bug 2 — IDOR), calling the route coroutine directly with an in-memory DB.

update_file(PATCH /files/{id}) must verify the target folder belongs to current_user before moving a
file into it — mirroring batch_move_files. Otherwise a user could move their file into another user's folder.
"""

import asyncio

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.infrastructure.database import Base
from app.infrastructure.models import File, Folder, User
from app.modules.storage.presentation.files import update_file
from app.modules.storage.presentation.schemas import FileUpdate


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


async def _flow_idor_move_into_other_users_folder():
    engine, Session = _sessionmaker()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with Session() as db:
        user_a = User(id=1, telegram_id=100, username="a")
        user_b = User(id=2, telegram_id=200, username="b")
        db.add_all([user_a, user_b])
        b_folder = Folder(user_id=2, name="B-private")  # belongs to user B
        db.add(b_folder)
        await db.flush()
        a_file = _file(1, None, "a_file", 1)  # user A's file, at root
        db.add(a_file)
        await db.commit()
        file_id, b_folder_id = a_file.id, b_folder.id

        # User A tries to move their file into user B's folder -> must be rejected with 404.
        with pytest.raises(HTTPException) as exc:
            await update_file(file_id, FileUpdate(folder_id=b_folder_id), db=db, current_user=user_a)
        assert exc.value.status_code == 404

        # File must be UNCHANGED (still at root, still owned by A).
        await db.rollback()
        reloaded = (await db.execute(select(File).where(File.id == file_id))).scalar_one()
        assert reloaded.folder_id is None, f"file must not have moved: {reloaded.folder_id}"
        assert reloaded.user_id == 1
    await engine.dispose()


def test_update_file_rejects_move_into_other_users_folder():
    asyncio.run(_flow_idor_move_into_other_users_folder())
