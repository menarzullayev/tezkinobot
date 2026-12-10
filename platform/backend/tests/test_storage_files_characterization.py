"""Characterization of the file routes that had no tests (0007 storage PR, files slice).

Pins progress upsert (including the IntegrityError race), get progress, share and revoke, batch move, delete, and
the not-found paths for other users' files and unknown ids. Expected values come from the current code. The
assertions do not change when the routes move to app/modules/storage.
"""

import asyncio
import re
import sqlite3
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.infrastructure.database import Base
from app.infrastructure.models import File, Folder, User, WatchProgress
from app.modules.storage.presentation.files import (
    batch_move_files,
    delete_file,
    get_file,
    get_progress,
    revoke_share,
    share_file,
    update_file,
    update_progress,
)
from app.schemas import FileUpdate, WatchProgressUpdate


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


def _file(user_id: int, folder_id: int | None, name: str, msg: int) -> File:
    return File(
        user_id=user_id,
        folder_id=folder_id,
        file_id=f"fid-{name}",
        file_unique_id=f"uid-{name}",
        channel_message_id=msg,
        file_name=name,
        file_size=10,
        file_type="video",
    )


def _two_users(db: AsyncSession) -> tuple[User, User]:
    me = User(id=1, telegram_id=100, username="me")
    other = User(id=2, telegram_id=200, username="other")
    db.add_all([me, other])
    return me, other


# ─────────────────────────── progress: POST/PUT upsert ───────────────────────────


def test_progress_first_write_creates_one_row_and_second_write_updates_it() -> None:
    async def flow(db: AsyncSession) -> None:
        me, _ = _two_users(db)
        f = _file(1, None, "a", 1)
        db.add(f)
        await db.commit()

        first = await update_progress(f.id, WatchProgressUpdate(position=10, duration=100), db=db, current_user=me)
        assert (first.position, first.duration, first.completed) == (10, 100, False)

        second = await update_progress(f.id, WatchProgressUpdate(position=55), db=db, current_user=me)
        assert second.id == first.id  # same row
        assert (second.position, second.duration) == (55, 100)  # no duration in the request keeps the old one

        rows = (await db.execute(WatchProgress.__table__.select())).all()
        assert len(rows) == 1

        got = await get_progress(f.id, db=db, current_user=me)
        assert got == {"position": 55, "duration": 100, "completed": False}

    _run_memory(flow)


def test_get_progress_without_row_returns_zeroes() -> None:
    async def flow(db: AsyncSession) -> None:
        me, _ = _two_users(db)
        f = _file(1, None, "a", 1)
        db.add(f)
        await db.commit()

        assert await get_progress(f.id, db=db, current_user=me) == {"position": 0, "duration": 0, "completed": False}

    _run_memory(flow)


def test_progress_for_other_users_or_unknown_file_is_404() -> None:
    async def flow(db: AsyncSession) -> None:
        me, _ = _two_users(db)
        theirs = _file(2, None, "theirs", 1)
        db.add(theirs)
        await db.commit()

        for bad_id in (theirs.id, 999_999):
            with pytest.raises(HTTPException) as exc:
                await update_progress(bad_id, WatchProgressUpdate(position=1), db=db, current_user=me)
            assert (exc.value.status_code, exc.value.detail) == (404, "File not found")

    _run_memory(flow)


@pytest.mark.xfail(
    strict=True,
    raises=Exception,
    reason="defect (not fixed in a move): after rollback() the current_user is expired and its lazy load in the "
    "IntegrityError branch of update_progress (files.py) raises MissingGreenlet; the race loser gets an error, not 200",
)
def test_progress_insert_race_loser_reloads_the_winners_row_and_updates_it(tmp_path: Path) -> None:
    """Two sessions save progress for the same file at once: the second insert hits the unique (user, file) index.

    The competing row is written from a second connection in the moment before our INSERT runs. The route must
    catch the IntegrityError, reload that row and update it, not return 500.
    """
    db_path = tmp_path / "race.db"

    async def main() -> None:
        engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", connect_args={"check_same_thread": False})
        session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        fired: list[int] = []

        def competing_insert(
            conn: object, cursor: object, statement: str, params: object, context: object, executemany: bool
        ) -> None:
            if not fired and re.match(r"\s*insert into watch_progress", statement, re.IGNORECASE):
                fired.append(1)
                raw = sqlite3.connect(str(db_path))
                raw.execute(
                    "INSERT INTO watch_progress (user_id, file_id, position, duration, completed, updated_at) VALUES (1, 1, 5, 100, 0, '2026-01-01 00:00:00')"
                )
                raw.commit()
                raw.close()

        async with session_factory() as db:
            me, _ = _two_users(db)
            f = _file(1, None, "a", 1)
            db.add(f)
            await db.commit()
            assert f.id == 1

            event.listen(engine.sync_engine, "before_cursor_execute", competing_insert)
            try:
                res = await update_progress(f.id, WatchProgressUpdate(position=42), db=db, current_user=me)
            finally:
                event.remove(engine.sync_engine, "before_cursor_execute", competing_insert)

        assert fired == [1]  # the race really happened
        assert res.position == 42  # the loser's value is written over the winner's row
        assert res.duration == 100  # no duration in the request: the winner's duration stays
        async with session_factory() as check:
            rows = (await check.execute(WatchProgress.__table__.select())).all()
        assert len(rows) == 1
        await engine.dispose()

    asyncio.run(main())


# ─────────────────────────── share and revoke ───────────────────────────


def test_share_sets_a_32_hex_public_hash_and_revoke_clears_it() -> None:
    async def flow(db: AsyncSession) -> None:
        me, _ = _two_users(db)
        f = _file(1, None, "a", 1)
        db.add(f)
        await db.commit()

        shared = await share_file(f.id, db=db, current_user=me)
        assert shared.public_hash is not None
        assert re.fullmatch(r"[0-9a-f]{32}", shared.public_hash)

        revoked = await revoke_share(f.id, db=db, current_user=me)
        assert revoked.public_hash is None

    _run_memory(flow)


def test_share_and_revoke_of_other_users_file_are_404() -> None:
    async def flow(db: AsyncSession) -> None:
        me, _ = _two_users(db)
        theirs = _file(2, None, "theirs", 1)
        db.add(theirs)
        await db.commit()

        for call in (share_file, revoke_share):
            with pytest.raises(HTTPException) as exc:
                await call(theirs.id, db=db, current_user=me)
            assert (exc.value.status_code, exc.value.detail) == (404, "File not found")

    _run_memory(flow)


# ─────────────────────────── get, rename, delete: other users and unknown ids ───────────────────────────


def test_get_and_update_of_other_users_or_unknown_file_are_404() -> None:
    async def flow(db: AsyncSession) -> None:
        me, _ = _two_users(db)
        theirs = _file(2, None, "theirs", 1)
        db.add(theirs)
        await db.commit()

        for bad_id in (theirs.id, 999_999):
            with pytest.raises(HTTPException) as got:
                await get_file(bad_id, db=db, current_user=me)
            assert (got.value.status_code, got.value.detail) == (404, "File not found")
            with pytest.raises(HTTPException) as upd:
                await update_file(bad_id, FileUpdate(file_name="x.mp4"), db=db, current_user=me)
            assert (upd.value.status_code, upd.value.detail) == (404, "File not found")

    _run_memory(flow)


def test_update_file_into_another_users_folder_is_404_and_nothing_changes() -> None:
    async def flow(db: AsyncSession) -> None:
        me, _ = _two_users(db)
        their_folder = Folder(user_id=2, name="Theirs")
        db.add(their_folder)
        await db.flush()
        mine = _file(1, None, "mine", 1)
        db.add(mine)
        await db.commit()

        with pytest.raises(HTTPException) as exc:
            await update_file(mine.id, FileUpdate(folder_id=their_folder.id), db=db, current_user=me)
        assert (exc.value.status_code, exc.value.detail) == (404, "Target folder not found")
        await db.refresh(mine)
        assert mine.folder_id is None

    _run_memory(flow)


def test_delete_file_removes_it_from_telegram_and_db_and_foreign_is_404(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[object] = []

    async def fake_delete(ids: object) -> None:
        sent.append(ids)

    monkeypatch.setattr("app.modules.storage.presentation.files.delete_from_storage_channel", fake_delete)

    async def flow(db: AsyncSession) -> None:
        me, _ = _two_users(db)
        mine = _file(1, None, "mine", 77)
        theirs = _file(2, None, "theirs", 78)
        db.add_all([mine, theirs])
        await db.commit()

        with pytest.raises(HTTPException) as exc:
            await delete_file(theirs.id, db=db, current_user=me)
        assert exc.value.status_code == 404
        assert sent == []

        res = await delete_file(mine.id, db=db, current_user=me)
        assert res == {"message": "File deleted successfully"}
        assert sent == [77]
        names = [r.file_name for r in (await db.execute(File.__table__.select())).all()]
        assert names == ["theirs"]

    _run_memory(flow)


# ─────────────────────────── batch move ───────────────────────────


def test_batch_move_moves_only_own_files_and_zero_moves_to_root() -> None:
    async def flow(db: AsyncSession) -> None:
        me, _ = _two_users(db)
        target = Folder(user_id=1, name="T")
        db.add(target)
        await db.flush()
        a = _file(1, None, "a", 1)
        b = _file(1, None, "b", 2)
        theirs = _file(2, None, "theirs", 3)
        db.add_all([a, b, theirs])
        await db.commit()

        res = await batch_move_files({"ids": [a.id, b.id, theirs.id], "folder_id": target.id}, db=db, current_user=me)
        assert res == {"message": "Moved 3 files"}  # the count is the ids sent, not the files moved
        rows = {r.file_name: r.folder_id for r in (await db.execute(File.__table__.select())).all()}
        assert rows == {"a": target.id, "b": target.id, "theirs": None}

        await batch_move_files({"ids": [a.id], "folder_id": 0}, db=db, current_user=me)
        rows = {r.file_name: r.folder_id for r in (await db.execute(File.__table__.select())).all()}
        assert rows["a"] is None

    _run_memory(flow)


def test_batch_move_into_another_users_folder_is_404_and_moves_nothing() -> None:
    async def flow(db: AsyncSession) -> None:
        me, _ = _two_users(db)
        their_folder = Folder(user_id=2, name="Theirs")
        db.add(their_folder)
        await db.flush()
        a = _file(1, None, "a", 1)
        db.add(a)
        await db.commit()

        with pytest.raises(HTTPException) as exc:
            await batch_move_files({"ids": [a.id], "folder_id": their_folder.id}, db=db, current_user=me)
        assert (exc.value.status_code, exc.value.detail) == (404, "Target folder not found")
        await db.refresh(a)
        assert a.folder_id is None

    _run_memory(flow)
