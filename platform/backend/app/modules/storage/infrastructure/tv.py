"""File and folder queries of the TV API. Same statements, same order as the former route; every query is owner-scoped.

Functions run on the caller's session and never commit (the TV API only reads).
"""

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.infrastructure.models import File, Folder


async def search_files(db: AsyncSession, user_id: int, pattern: str, limit: int) -> list[File]:
    """The user's files whose name matches ``pattern`` (a LIKE pattern the caller escaped), newest first."""
    files_query = (
        select(File)
        .where(
            File.user_id == user_id,
            File.file_name.ilike(pattern, escape="\\"),
        )
        .options(selectinload(File.watch_progress))
        .order_by(desc(File.created_at))
        .limit(limit)
    )
    return list((await db.execute(files_query)).scalars().all())


async def search_folders(db: AsyncSession, user_id: int, pattern: str, limit: int) -> list[Folder]:
    """The user's folders whose name matches ``pattern`` (a LIKE pattern the caller escaped), by name."""
    folders_query = (
        select(Folder)
        .where(
            Folder.user_id == user_id,
            Folder.name.ilike(pattern, escape="\\"),
        )
        .order_by(Folder.name)
        .limit(limit)
    )
    return list((await db.execute(folders_query)).scalars().all())


async def subfolders(db: AsyncSession, user_id: int, folder_id: int) -> list[Folder]:
    result = await db.execute(
        select(Folder).where(Folder.user_id == user_id, Folder.parent_id == folder_id).order_by(Folder.name)
    )
    return list(result.scalars().all())


async def files_in_folder_of_user(db: AsyncSession, user_id: int, folder_id: int) -> list[File]:
    result = await db.execute(
        select(File)
        .where(File.user_id == user_id, File.folder_id == folder_id)
        .options(selectinload(File.watch_progress))
        .order_by(File.file_name)
    )
    return list(result.scalars().all())


async def all_folders_of_user(db: AsyncSession, user_id: int) -> list[Folder]:
    """Every folder of the user, for the breadcrumb walk (one query instead of one per ancestor)."""
    return list((await db.execute(select(Folder).where(Folder.user_id == user_id))).scalars().all())
