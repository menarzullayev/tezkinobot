"""Characterization of app/presentation/api/tv.py before it moves (0008.42, PR2a-2).

Pins the TV home (browse) and folder detail responses. Expected values come from the current code
(characterization, not a spec).
"""

import asyncio
from collections.abc import Awaitable, Callable

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.infrastructure.database import Base
from app.infrastructure.models import Folder, User
from app.presentation.api.tv import tv_browse, tv_folder_detail


def _run_with_db(flow: Callable[[AsyncSession], Awaitable[None]]) -> None:
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _main() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with session_factory() as db:
            await flow(db)

    asyncio.run(_main())


def test_tv_browse_for_a_user_without_data_returns_three_empty_lists() -> None:
    async def flow(db: AsyncSession) -> None:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        await db.commit()

        body = await tv_browse(db=db, current_user=user)

        assert body == {"continue_watching": [], "recent": [], "folders": []}

    _run_with_db(flow)


def test_tv_browse_lists_only_top_level_folders_sorted_by_name() -> None:
    async def flow(db: AsyncSession) -> None:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        zeta = Folder(user_id=1, name="Zeta")
        alpha = Folder(user_id=1, name="Alpha")
        db.add_all([zeta, alpha])
        await db.flush()
        db.add(Folder(user_id=1, name="Nested", parent_id=alpha.id))
        await db.commit()

        body = await tv_browse(db=db, current_user=user)

        assert [f["name"] for f in body["folders"]] == ["Alpha", "Zeta"]
        assert all(f["parent_id"] is None for f in body["folders"])
        assert all(f["file_count"] is None for f in body["folders"])

    _run_with_db(flow)


def test_tv_folder_detail_for_missing_or_foreign_folder_is_404() -> None:
    async def flow(db: AsyncSession) -> None:
        me = User(id=1, telegram_id=100, username="me")
        other = User(id=2, telegram_id=200, username="other")
        db.add_all([me, other])
        db.add(Folder(user_id=2, name="Theirs"))
        await db.commit()

        with pytest.raises(HTTPException) as exc:
            await tv_folder_detail(folder_id=1, db=db, current_user=me)

        assert exc.value.status_code == 404
        assert exc.value.detail == "Folder not found"

    _run_with_db(flow)


def test_tv_folder_detail_lists_subfolders_sorted_by_name() -> None:
    async def flow(db: AsyncSession) -> None:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        parent = Folder(user_id=1, name="Parent")
        db.add(parent)
        await db.flush()
        db.add_all(
            [
                Folder(user_id=1, name="Kid-b", parent_id=parent.id),
                Folder(user_id=1, name="Kid-a", parent_id=parent.id),
            ]
        )
        await db.commit()

        body = await tv_folder_detail(folder_id=parent.id, db=db, current_user=user)

        assert [f["name"] for f in body["subfolders"]] == ["Kid-a", "Kid-b"]

    _run_with_db(flow)
