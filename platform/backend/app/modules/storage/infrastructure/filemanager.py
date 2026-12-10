"""Queries of the bot file manager. Same statements, same session, same order as the former handlers.

Every function runs on the caller's session. None commits: the handler owns the commit points (db.commit() stays in
the presentation module, next to the statements it follows).
"""

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models import File, Folder, User


async def user_by_telegram_id(db: AsyncSession, telegram_id: int) -> User | None:
    return (await db.execute(select(User).where(User.telegram_id == telegram_id))).scalar_one_or_none()


async def recent_files_by_telegram_id(db: AsyncSession, telegram_id: int) -> list[File]:
    """The ten newest files of the Telegram user (the /myfiles list and the "my files" button)."""
    result = await db.execute(
        select(File)
        .where(File.user_id == select(User.id).where(User.telegram_id == telegram_id).scalar_subquery())
        .order_by(File.created_at.desc())
        .limit(10)
    )
    return list(result.scalars().all())


async def root_folders(db: AsyncSession, user_id: int) -> list[Folder]:
    result = await db.execute(
        select(Folder).where(Folder.user_id == user_id, Folder.parent_id.is_(None)).order_by(Folder.name)
    )
    return list(result.scalars().all())


async def root_folder_named(db: AsyncSession, user_id: int, name: str) -> Folder | None:
    return (
        await db.execute(
            select(Folder).where(Folder.user_id == user_id, Folder.name == name, Folder.parent_id.is_(None))
        )
    ).scalar_one_or_none()


async def folder_named(db: AsyncSession, user_id: int, name: str) -> Folder | None:
    return (await db.execute(select(Folder).where(Folder.user_id == user_id, Folder.name == name))).scalar_one_or_none()


async def all_folders_ordered(db: AsyncSession, user_id: int) -> list[Folder]:
    """Every folder of the user, roots and nested ones alike (the move picker)."""
    result = await db.execute(select(Folder).where(Folder.user_id == user_id).order_by(Folder.name))
    return list(result.scalars().all())


async def owned_file(db: AsyncSession, user_id: int, file_id: int | None) -> File | None:
    return (await db.execute(select(File).where(File.id == file_id, File.user_id == user_id))).scalar_one_or_none()


async def owned_folder(db: AsyncSession, user_id: int, folder_id: int | None) -> Folder | None:
    return (
        await db.execute(select(Folder).where(Folder.id == folder_id, Folder.user_id == user_id))
    ).scalar_one_or_none()


async def owned_file_of_telegram_user(db: AsyncSession, telegram_id: int, file_id: int | None) -> File | None:
    """A file of the Telegram user, or None: another user's id and an unknown id look the same."""
    user = await user_by_telegram_id(db, telegram_id)
    if user is None:
        return None
    return await owned_file(db, user.id, file_id)


async def owned_folder_of_telegram_user(db: AsyncSession, telegram_id: int, folder_id: int | None) -> Folder | None:
    """A folder of the Telegram user, or None: another user's id and an unknown id look the same."""
    user = await user_by_telegram_id(db, telegram_id)
    if user is None:
        return None
    return await owned_folder(db, user.id, folder_id)


async def files_in_folder(db: AsyncSession, folder_id: int, limit: int) -> list[File]:
    result = await db.execute(select(File).where(File.folder_id == folder_id).limit(limit))
    return list(result.scalars().all())


async def count_files_in_folder(db: AsyncSession, folder_id: int) -> int:
    return (await db.execute(select(func.count()).where(File.folder_id == folder_id))).scalar() or 0


async def detach_files_from_folder(db: AsyncSession, folder_id: int) -> None:
    """Move the files of a folder to the root. No commit."""
    await db.execute(update(File).where(File.folder_id == folder_id).values(folder_id=None))


async def delete_row(db: AsyncSession, row: File | Folder) -> None:
    """Mark one file or folder for deletion. No commit."""
    await db.delete(row)
