"""File queries for the storage module. Same statements, same session, same order as the former routes.

Functions run on the caller's session and never commit or roll back; the route owns the commit points.
"""

from sqlalchemy import desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.infrastructure.models import File, WatchProgress
from app.shared.like import escape_like


async def list_page(
    db: AsyncSession,
    user_id: int,
    folder_id: int | None,
    file_type: str | None,
    search: str | None,
    page: int,
    per_page: int,
) -> tuple[int | None, list[File]]:
    """One page of the user's files with the total count (count first, then the page)."""
    query = select(File).where(File.user_id == user_id).options(selectinload(File.watch_progress))

    # Apply filters
    if folder_id is not None:
        query = query.where(File.folder_id == folder_id)
    elif not search and not file_type:
        # If simply browsing (no search/filter), only show files in root (folder_id is NULL)
        query = query.where(File.folder_id.is_(None))

    if file_type:
        query = query.where(File.file_type == file_type)
    if search:
        query = query.where(File.file_name.ilike(f"%{escape_like(search)}%", escape="\\"))

    # Get total count
    count_query = select(func.count()).select_from(query.subquery())
    total = (await db.execute(count_query)).scalar()

    # Apply pagination
    query = query.order_by(File.created_at.desc())
    query = query.offset((page - 1) * per_page).limit(per_page)

    result = await db.execute(query)
    return total, list(result.scalars().all())


async def total_size(db: AsyncSession, user_id: int) -> int:
    """Sum of file sizes of the user (0 when none)."""
    query = select(func.sum(File.file_size)).where(File.user_id == user_id)
    result = await db.execute(query)
    return result.scalar() or 0


async def own_file(db: AsyncSession, user_id: int, file_id: int) -> File | None:
    """The file if it belongs to the user, with its watch progress loaded."""
    result = await db.execute(
        select(File).where(File.id == file_id, File.user_id == user_id).options(selectinload(File.watch_progress))
    )
    return result.scalar_one_or_none()


async def own_file_plain(db: AsyncSession, user_id: int, file_id: int) -> File | None:
    """The file if it belongs to the user (no relationship loaded)."""
    result = await db.execute(select(File).where(File.id == file_id, File.user_id == user_id))
    return result.scalar_one_or_none()


async def file_by_public_hash(db: AsyncSession, public_hash: str) -> File | None:
    """The file behind a public share link (no ownership check: the hash is the credential)."""
    result = await db.execute(select(File).where(File.public_hash == public_hash))
    return result.scalar_one_or_none()


async def own_files_by_ids(db: AsyncSession, user_id: int, file_ids: list[int]) -> list[File]:
    """The files among file_ids that belong to the user."""
    result = await db.execute(select(File).where(File.id.in_(file_ids), File.user_id == user_id))
    return list(result.scalars().all())


async def file_with_progress(db: AsyncSession, file_id: int) -> File:
    """Reload a file with its watch progress (after a change). Raises if it does not exist."""
    result = await db.execute(select(File).where(File.id == file_id).options(selectinload(File.watch_progress)))
    return result.scalar_one()


async def own_progress(db: AsyncSession, user_id: int, file_id: int) -> WatchProgress | None:
    """The user's watch progress row for the file, or None."""
    result = await db.execute(
        select(WatchProgress).where(WatchProgress.file_id == file_id, WatchProgress.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def progress_row_after_race(db: AsyncSession, user_id: int, file_id: int) -> WatchProgress:
    """The progress row another session just inserted (after an IntegrityError). Raises if missing."""
    return (
        await db.execute(
            select(WatchProgress).where(WatchProgress.file_id == file_id, WatchProgress.user_id == user_id)
        )
    ).scalar_one()


async def reparent_files(db: AsyncSession, user_id: int, file_ids: list[int], folder_id: int | None) -> None:
    """Move the user's files in file_ids to folder_id (None = root). No commit."""
    await db.execute(update(File).where(File.id.in_(file_ids), File.user_id == user_id).values(folder_id=folder_id))


async def delete_row(db: AsyncSession, file: File) -> None:
    """Mark one file for deletion. No commit."""
    await db.delete(file)


async def fetch_recent_files(db: AsyncSession, user_id: int, limit: int) -> list[File]:
    """Get recently added files across all folders."""
    query = (
        select(File)
        .where(File.user_id == user_id)
        .options(selectinload(File.watch_progress))
        .order_by(desc(File.created_at))
        .limit(limit)
    )
    result = await db.execute(query)
    return list(result.scalars().all())


async def fetch_continue_watching_files(db: AsyncSession, user_id: int, limit: int) -> list[File]:
    """Get files with watch progress (not completed)."""
    query = (
        select(File)
        .join(WatchProgress, File.id == WatchProgress.file_id)
        .where(
            File.user_id == user_id,
            WatchProgress.user_id == user_id,
            WatchProgress.position > 0,
            WatchProgress.completed == False,
        )
        .options(selectinload(File.watch_progress))
        .order_by(desc(WatchProgress.updated_at))
        .limit(limit)
    )
    result = await db.execute(query)
    return list(result.scalars().unique().all())
