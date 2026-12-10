"""Folder queries for the storage module. Same statements, same session, same order as the former routes.

Every function runs on the caller's session; none commits unless its name says so.
"""

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models import File, Folder


DESCENDANT_IDS_SQL = text(
    """
    WITH RECURSIVE subfolders AS (
        SELECT id FROM folders WHERE id = :root_id
        UNION
        SELECT f.id FROM folders f INNER JOIN subfolders sf ON f.parent_id = sf.id
    )
    SELECT id FROM subfolders
    """
)


async def descendant_folder_ids(db: AsyncSession, root_id: int) -> list[int]:
    """Root folder + all descendant folder ids (recursive CTE).

    Tested on Postgres and SQLite. The recursive CTE needs MySQL 8.0+ and does not work silently on MariaDB;
    MySQL is not supported anyway (audit 2026-07-20).
    """
    return list((await db.execute(DESCENDANT_IDS_SQL, {"root_id": root_id})).scalars().all())


async def list_children_with_counts(db: AsyncSession, user_id: int, parent_id: int | None) -> list[tuple[Folder, int]]:
    """Folders of one parent (None = root) with their direct file counts, ordered by name."""
    stmt = (
        select(Folder, func.count(File.id).label("file_count"))
        .outerjoin(File, File.folder_id == Folder.id)
        .where(Folder.user_id == user_id)
        .group_by(Folder.id)
        .order_by(Folder.name)
    )
    if parent_id is not None:
        stmt = stmt.where(Folder.parent_id == parent_id)
    else:
        stmt = stmt.where(Folder.parent_id.is_(None))
    result = await db.execute(stmt)
    return [(folder, file_count) for folder, file_count in result.all()]


async def list_all_with_counts(db: AsyncSession, user_id: int) -> list[tuple[Folder, int]]:
    """Every folder of the user with its direct file count, ordered by name."""
    stmt = (
        select(Folder, func.count(File.id).label("file_count"))
        .outerjoin(File, File.folder_id == Folder.id)
        .where(Folder.user_id == user_id)
        .group_by(Folder.id)
        .order_by(Folder.name)
    )
    result = await db.execute(stmt)
    return [(folder, file_count) for folder, file_count in result.all()]


async def get_with_count(db: AsyncSession, user_id: int, folder_id: int) -> tuple[Folder, int] | None:
    """One folder of the user with its direct file count, or None."""
    stmt = (
        select(Folder, func.count(File.id).label("file_count"))
        .outerjoin(File, File.folder_id == Folder.id)
        .where(Folder.id == folder_id, Folder.user_id == user_id)
        .group_by(Folder.id)
    )
    result = await db.execute(stmt)
    row = result.first()
    if not row:
        return None
    return row[0], row[1]


async def owned_folder(db: AsyncSession, user_id: int, folder_id: int) -> Folder | None:
    """The folder if it belongs to the user, else None."""
    result = await db.execute(select(Folder).where(Folder.id == folder_id, Folder.user_id == user_id))
    return result.scalar_one_or_none()


async def owned_folders_by_ids(db: AsyncSession, user_id: int, folder_ids: list[int]) -> list[Folder]:
    """The folders among folder_ids that belong to the user."""
    result = await db.execute(select(Folder).where(Folder.id.in_(folder_ids), Folder.user_id == user_id))
    return list(result.scalars().all())


async def sibling_name_taken(db: AsyncSession, user_id: int, parent_id: int | None, name: str) -> bool:
    """True when the user already has a folder with this name under the same parent."""
    existing = await db.execute(
        select(Folder).where(
            Folder.user_id == user_id,
            Folder.parent_id == parent_id,
            Folder.name == name,
        )
    )
    return existing.scalar_one_or_none() is not None


async def add_folder_and_commit(db: AsyncSession, folder: Folder) -> None:
    """Insert, commit and reload the folder."""
    db.add(folder)
    await db.commit()
    await db.refresh(folder)


async def commit_and_refresh(db: AsyncSession, folder: Folder) -> None:
    """Commit the pending changes of one folder and reload it."""
    await db.commit()
    await db.refresh(folder)


async def direct_file_count(db: AsyncSession, folder_id: int) -> int:
    """Files directly in the folder (not in subfolders)."""
    return (await db.execute(select(func.count(File.id)).where(File.folder_id == folder_id))).scalar() or 0


async def files_in_folders(db: AsyncSession, folder_ids: list[int]) -> list[File]:
    """All files whose folder is in folder_ids."""
    return list((await db.execute(select(File).where(File.folder_id.in_(folder_ids)))).scalars().all())


async def reparent_files(db: AsyncSession, folder_ids: list[int], target: int | None) -> None:
    """Move every file in folder_ids to target (None = root). No commit."""
    await db.execute(update(File).where(File.folder_id.in_(folder_ids)).values(folder_id=target))


async def delete_files_in_folders(db: AsyncSession, folder_ids: list[int]) -> None:
    """Delete every file in folder_ids from the database. No commit."""
    await db.execute(delete(File).where(File.folder_id.in_(folder_ids)))


async def set_parent_of_folders(db: AsyncSession, user_id: int, folder_ids: list[int], parent_id: int | None) -> None:
    """Set the parent of the user's folders in folder_ids. No commit."""
    await db.execute(
        update(Folder).where(Folder.id.in_(folder_ids), Folder.user_id == user_id).values(parent_id=parent_id)
    )


async def delete_folder_row(db: AsyncSession, folder: Folder) -> None:
    """Mark one folder for deletion. No commit."""
    await db.delete(folder)
