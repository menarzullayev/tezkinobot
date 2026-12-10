"""Behavioral coverage for the File Manager router (rename/move/delete/share/progress) + streaming range parsing.

These call the route coroutines directly with an in-memory SQLite DB and a seeded ``current_user`` — the same
style as ``test_files_logic.py`` / ``test_folders_logic.py``. The Telegram storage-channel delete is mocked so no
MTProto/Bot API is needed; deletion tests assert the mock is invoked with the file's channel message id, because
a file row disappearing without the backing Telegram message being removed is the data-handling bug class this
module already regressed on twice.

Pins:
- update_file: rename persists (sanitized); moving into an OWN folder succeeds. (Foreign-folder IDOR -> 404 is
  covered in test_files_logic.py.)
- batch_move_files: all files reparented; a foreign folder id rejects (404) and moves NOTHING.
- delete_file / batch_delete_files: DB row(s) gone AND delete_from_storage_channel called with the message id(s).
- share_file / revoke_share: public_hash lifecycle + derivable public stream url; re-share rotates the hash.
- update_progress: create then update-in-place (no duplicate row); the unique index + IntegrityError recovery
  sequence (the endpoint's own concurrent-race branch can't be driven under aiosqlite — see that test's docstring).
- parse_range_header: header parsing + end-clamp edge cases (pure function).
"""

import asyncio

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.infrastructure.database import Base
from app.infrastructure.models import File, Folder, User, WatchProgress
from app.modules.storage.presentation import files as files_router
from app.modules.storage.presentation.files import (
    batch_delete_files,
    batch_move_files,
    delete_file,
    revoke_share,
    share_file,
    update_file,
    update_progress,
)
from app.presentation.api.streaming import parse_range_header
from app.modules.storage.presentation.schemas import FileUpdate, WatchProgressUpdate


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


class _DeleteRecorder:
    """Async stand-in for telegram.delete_from_storage_channel — records what it was asked to delete."""

    def __init__(self):
        self.calls = []

    async def __call__(self, message_ids):
        self.calls.append(message_ids)
        return True


# ── rename / move ────────────────────────────────────────────────────


async def _flow_rename_persists():
    engine, Session = _sessionmaker()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with Session() as db:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        f = _file(1, None, "old_name.mp4", 1)
        db.add(f)
        await db.commit()
        file_id = f.id

        resp = await update_file(file_id, FileUpdate(file_name="new_name.mp4"), db=db, current_user=user)
        assert resp.file_name == "new_name.mp4"

        reloaded = (await db.execute(select(File).where(File.id == file_id))).scalar_one()
        assert reloaded.file_name == "new_name.mp4", f"rename must persist: {reloaded.file_name}"
    await engine.dispose()


async def _flow_move_into_own_folder_succeeds():
    engine, Session = _sessionmaker()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with Session() as db:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        own = Folder(user_id=1, name="Own")
        db.add(own)
        await db.flush()
        f = _file(1, None, "f.mp4", 1)
        db.add(f)
        await db.commit()
        file_id, own_id = f.id, own.id

        resp = await update_file(file_id, FileUpdate(folder_id=own_id), db=db, current_user=user)
        assert resp.folder_id == own_id

        reloaded = (await db.execute(select(File).where(File.id == file_id))).scalar_one()
        assert reloaded.folder_id == own_id, f"file must move into own folder: {reloaded.folder_id}"
    await engine.dispose()


async def _flow_batch_move_reparents_all():
    engine, Session = _sessionmaker()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with Session() as db:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        dest = Folder(user_id=1, name="Dest")
        db.add(dest)
        await db.flush()
        f1 = _file(1, None, "f1", 1)
        f2 = _file(1, None, "f2", 2)
        db.add_all([f1, f2])
        await db.commit()
        ids, dest_id = [f1.id, f2.id], dest.id

        await batch_move_files({"ids": ids, "folder_id": dest_id}, db=db, current_user=user)

        moved = (await db.execute(select(File).where(File.id.in_(ids)))).scalars().all()
        assert all(m.folder_id == dest_id for m in moved), f"all files must reparent: {[m.folder_id for m in moved]}"
    await engine.dispose()


async def _flow_batch_move_foreign_folder_rejected_moves_nothing():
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
        f1 = _file(1, None, "f1", 1)  # user A's files at root
        f2 = _file(1, None, "f2", 2)
        db.add_all([f1, f2])
        await db.commit()
        ids, b_folder_id = [f1.id, f2.id], b_folder.id

        # A tries to batch-move their files into B's folder -> 404, and NOTHING may move (ownership guard).
        with pytest.raises(HTTPException) as exc:
            await batch_move_files({"ids": ids, "folder_id": b_folder_id}, db=db, current_user=user_a)
        assert exc.value.status_code == 404

        await db.rollback()
        after = (await db.execute(select(File).where(File.id.in_(ids)))).scalars().all()
        assert all(a.folder_id is None for a in after), (
            f"no file may move on rejected batch: {[a.folder_id for a in after]}"
        )
    await engine.dispose()


# ── delete (must remove the Telegram storage message) ────────────────


async def _flow_delete_removes_row_and_storage_message(recorder: _DeleteRecorder) -> None:
    engine, Session = _sessionmaker()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with Session() as db:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        f = _file(1, None, "f.mp4", 4242)  # channel_message_id = 4242
        db.add(f)
        await db.commit()
        file_id = f.id

        await delete_file(file_id, db=db, current_user=user)

        gone = (await db.execute(select(File).where(File.id == file_id))).scalar_one_or_none()
        assert gone is None, "file row must be deleted"
        assert recorder.calls == [4242], f"storage-channel delete must be called with the message id: {recorder.calls}"
    await engine.dispose()


async def _flow_batch_delete_removes_rows_and_storage_messages(recorder: _DeleteRecorder) -> None:
    engine, Session = _sessionmaker()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with Session() as db:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        f1 = _file(1, None, "f1", 11)
        f2 = _file(1, None, "f2", 22)
        db.add_all([f1, f2])
        await db.commit()
        ids = [f1.id, f2.id]

        await batch_delete_files(ids, db=db, current_user=user)

        remaining = (await db.execute(select(File).where(File.id.in_(ids)))).scalars().all()
        assert remaining == [], "all rows must be deleted"
        assert len(recorder.calls) == 1, f"one batch delete call expected: {recorder.calls}"
        assert sorted(recorder.calls[0]) == [11, 22], f"batch delete must pass both message ids: {recorder.calls}"
    await engine.dispose()


# ── share / revoke public-hash lifecycle ─────────────────────────────


async def _flow_share_revoke_lifecycle():
    engine, Session = _sessionmaker()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with Session() as db:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        f = _file(1, None, "f.mp4", 1)
        db.add(f)
        await db.commit()
        file_id = f.id

        # share -> stable hash set + public stream url derivable from it
        shared = await share_file(file_id, db=db, current_user=user)
        first_hash = shared.public_hash
        assert first_hash and len(first_hash) == 32, f"share must set a 32-hex hash: {first_hash!r}"
        assert shared.public_stream_url == f"/api/stream/s/{first_hash}"
        assert (await db.execute(select(File.public_hash).where(File.id == file_id))).scalar_one() == first_hash

        # re-share rotates the hash (regenerates, stays valid)
        reshared = await share_file(file_id, db=db, current_user=user)
        assert reshared.public_hash and reshared.public_hash != first_hash, "re-share must rotate the hash"

        # revoke -> hash cleared, no public url
        revoked = await revoke_share(file_id, db=db, current_user=user)
        assert revoked.public_hash is None, "revoke must clear the hash"
        assert revoked.public_stream_url is None
        assert (await db.execute(select(File.public_hash).where(File.id == file_id))).scalar_one() is None
    await engine.dispose()


# ── watch-progress upsert ────────────────────────────────────────────


async def _flow_progress_upsert_no_duplicate():
    engine, Session = _sessionmaker()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with Session() as db:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        f = _file(1, None, "f.mp4", 1)
        db.add(f)
        await db.commit()
        file_id = f.id

        # first save -> row created
        await update_progress(file_id, WatchProgressUpdate(position=30), db=db, current_user=user)
        # second save -> updated IN PLACE (no duplicate row)
        await update_progress(file_id, WatchProgressUpdate(position=75, duration=120), db=db, current_user=user)

        rows = (await db.execute(select(WatchProgress).where(WatchProgress.file_id == file_id))).scalars().all()
        assert len(rows) == 1, f"upsert must not duplicate rows: {len(rows)}"
        assert rows[0].position == 75, f"position must be updated in place: {rows[0].position}"
        assert rows[0].duration == 120, f"duration must be updated in place: {rows[0].duration}"
    await engine.dispose()


async def _flow_progress_unique_constraint_and_recovery():
    """The (user_id, file_id) unique index + the endpoint's IntegrityError recovery *sequence*.

    update_progress guards the concurrent first-write race (audit G): if two requests both find no existing row
    and both INSERT, the loser hits idx_watch_user_file and the code recovers (rollback -> reselect -> update)
    instead of 500-ing on the unique violation. The endpoint's own branch cannot be driven deterministically
    under the aiosqlite test driver (aiosqlite corrupts SQLAlchemy's greenlet context whenever an IntegrityError
    is raised mid-flight — reproducible both by faking the SELECT-miss and by genuine concurrency; production runs
    on psycopg/asyncpg, which are unaffected). So this pins the two invariants the branch depends on, run linearly:
    (1) the unique index actually rejects a duplicate (user_id, file_id); (2) the exact recovery sequence the
    endpoint performs converges to a single, updated row.
    """
    engine, Session = _sessionmaker()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with Session() as db:
        user = User(id=1, telegram_id=100, username="u")
        db.add(user)
        f = _file(1, None, "f.mp4", 1)
        db.add(f)
        await db.commit()
        file_id = f.id

        # The "winner" of the race already committed a progress row for (user, file).
        db.add(WatchProgress(user_id=1, file_id=file_id, position=10, completed=False))
        await db.commit()

        # (1) A second INSERT for the same (user, file) must violate idx_watch_user_file — this is the exact
        # error update_progress catches. If the unique index were dropped this would silently pass and duplicate.
        db.add(WatchProgress(user_id=1, file_id=file_id, position=99, completed=False))
        with pytest.raises(IntegrityError):
            await db.commit()

        # (2) Recovery sequence the endpoint runs on that IntegrityError: rollback -> reselect existing -> update.
        await db.rollback()
        recovered = (
            await db.execute(select(WatchProgress).where(WatchProgress.file_id == file_id, WatchProgress.user_id == 1))
        ).scalar_one()
        recovered.position = 99
        await db.commit()

        count = (
            await db.execute(select(func.count()).select_from(WatchProgress).where(WatchProgress.file_id == file_id))
        ).scalar()
        assert count == 1, f"recovery must not create a second row: {count}"
        assert recovered.position == 99, f"recovery must apply the update to the existing row: {recovered.position}"
    await engine.dispose()


# ── test entrypoints ─────────────────────────────────────────────────


def test_update_file_rename_persists():
    asyncio.run(_flow_rename_persists())


def test_update_file_move_into_own_folder_succeeds():
    asyncio.run(_flow_move_into_own_folder_succeeds())


def test_batch_move_reparents_all_files():
    asyncio.run(_flow_batch_move_reparents_all())


def test_batch_move_foreign_folder_rejected_moves_nothing():
    asyncio.run(_flow_batch_move_foreign_folder_rejected_moves_nothing())


def test_delete_file_removes_row_and_storage_message(monkeypatch):
    recorder = _DeleteRecorder()
    monkeypatch.setattr(files_router, "delete_from_storage_channel", recorder)
    asyncio.run(_flow_delete_removes_row_and_storage_message(recorder))


def test_batch_delete_removes_rows_and_storage_messages(monkeypatch):
    recorder = _DeleteRecorder()
    monkeypatch.setattr(files_router, "delete_from_storage_channel", recorder)
    asyncio.run(_flow_batch_delete_removes_rows_and_storage_messages(recorder))


def test_share_revoke_public_hash_lifecycle():
    asyncio.run(_flow_share_revoke_lifecycle())


def test_progress_upsert_updates_in_place_no_duplicate():
    asyncio.run(_flow_progress_upsert_no_duplicate())


def test_progress_unique_constraint_and_integrity_recovery():
    asyncio.run(_flow_progress_unique_constraint_and_recovery())


# ── parse_range_header (pure function) ───────────────────────────────


@pytest.mark.parametrize(
    ("header", "size", "expected"),
    [
        (None, 1000, (0, 999)),  # no header -> full range
        ("", 1000, (0, 999)),  # empty header -> full range
        ("bytes=0-", 1000, (0, 999)),  # open-ended -> to EOF
        ("bytes=500-999", 1000, (500, 999)),  # explicit closed range
        ("bytes=500-999", 800, (500, 799)),  # end past EOF -> clamped to size-1
        ("bytes=abc", 1000, (0, 999)),  # unparseable -> full range
        ("bytes=5000-", 1000, (5000, 999)),  # start past EOF -> caller (route) rejects with 416
        ("bytes=200-100", 1000, (200, 100)),  # reversed range -> caller (route) rejects with 416
    ],
)
def test_parse_range_header(header, size, expected):
    assert parse_range_header(header, size) == expected
