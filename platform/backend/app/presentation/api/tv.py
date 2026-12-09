"""
TV-specific API endpoints optimized for Android TV clients.
"""

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.presentation.api.deps.auth_deps import get_current_user
from app.config import get_settings
from app.infrastructure.database import get_db
from app.infrastructure.models import File, Folder, User
from app.services import add_urls_to_file, escape_like, fetch_continue_watching_files, fetch_recent_files

router = APIRouter(prefix="/tv", tags=["TV"])
settings = get_settings()


@router.get("/browse", response_model=None)
async def tv_browse(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """
    Get TV home screen data in a single request.
    Returns continue watching, recent files, and folders.
    Optimized for TV client to minimize API calls.
    """
    # Get continue watching
    continue_watching = await fetch_continue_watching_files(db, current_user.id, 20)

    # Get recent files
    recent_files = await fetch_recent_files(db, current_user.id, 20)

    # Get top-level folders
    folders_query = (
        select(Folder).where(Folder.user_id == current_user.id, Folder.parent_id.is_(None)).order_by(Folder.name)
    )
    folders_result = await db.execute(folders_query)
    folders = folders_result.scalars().all()

    return {
        "continue_watching": [add_urls_to_file(f) for f in continue_watching],
        "recent": [add_urls_to_file(f) for f in recent_files],
        "folders": [
            {
                "id": f.id,
                "name": f.name,
                "parent_id": f.parent_id,
                "file_count": None,  # Can be computed if needed
            }
            for f in folders
        ],
    }


@router.get("/continue", response_model=None)
async def tv_continue_watching(
    limit: int = Query(20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Get continue watching list for TV."""
    files = await fetch_continue_watching_files(db, current_user.id, limit)
    return [add_urls_to_file(f) for f in files]


@router.get("/recent", response_model=None)
async def tv_recent_files(
    limit: int = Query(20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Get recently added files for TV."""
    files = await fetch_recent_files(db, current_user.id, limit)
    return [add_urls_to_file(f) for f in files]


@router.get("/search", response_model=None)
async def tv_search(
    q: str = Query(..., min_length=1),
    limit: int = Query(30, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Search files for TV client."""
    # Search files by name
    files_query = (
        select(File)
        .where(
            File.user_id == current_user.id,
            File.file_name.ilike(f"%{escape_like(q)}%", escape="\\"),
        )
        .options(selectinload(File.watch_progress))
        .order_by(desc(File.created_at))
        .limit(limit)
    )
    files_result = await db.execute(files_query)
    files = files_result.scalars().all()

    # Search folders by name
    folders_query = (
        select(Folder)
        .where(
            Folder.user_id == current_user.id,
            Folder.name.ilike(f"%{escape_like(q)}%", escape="\\"),
        )
        .order_by(Folder.name)
        .limit(20)
    )
    folders_result = await db.execute(folders_query)
    folders = folders_result.scalars().all()

    return {
        "files": [add_urls_to_file(f) for f in files],
        "folders": [{"id": f.id, "name": f.name, "parent_id": f.parent_id} for f in folders],
    }


@router.get("/folder/{folder_id}", response_model=None)
async def tv_folder_detail(
    folder_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """
    Get folder details with files and subfolders for TV client.
    Returns folder info, subfolders, files, and parent path for navigation.
    """
    from fastapi import HTTPException

    # Get the folder
    folder_result = await db.execute(select(Folder).where(Folder.id == folder_id, Folder.user_id == current_user.id))
    folder = folder_result.scalar_one_or_none()

    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")

    # Get subfolders
    subfolders_result = await db.execute(
        select(Folder).where(Folder.user_id == current_user.id, Folder.parent_id == folder_id).order_by(Folder.name)
    )
    subfolders = subfolders_result.scalars().all()

    # Get files in this folder
    files_result = await db.execute(
        select(File)
        .where(File.user_id == current_user.id, File.folder_id == folder_id)
        .options(selectinload(File.watch_progress))
        .order_by(File.file_name)
    )
    files = files_result.scalars().all()

    # Build parent path for breadcrumb navigation. AUD-H: fetch the owner's folders ONCE and walk the
    # ancestor chain in memory (was an O(depth) N+1 — one SELECT per ancestor). ORM-typed, dialect-safe.
    parent_path = []
    if folder.parent_id:
        owner_folders = (await db.execute(select(Folder).where(Folder.user_id == folder.user_id))).scalars().all()
        by_id = {f.id: f for f in owner_folders}
        chain = []
        node = by_id.get(folder.parent_id)
        while node is not None:
            chain.append(node)
            node = by_id.get(node.parent_id) if node.parent_id else None
        for parent in reversed(chain):  # root -> immediate parent
            parent_path.append(
                {
                    "id": parent.id,
                    "name": parent.name,
                    "parent_id": parent.parent_id,
                    "user_id": parent.user_id,
                    "created_at": parent.created_at.isoformat() if parent.created_at else None,
                    "updated_at": parent.updated_at.isoformat() if parent.updated_at else None,
                }
            )

    return {
        "folder": {
            "id": folder.id,
            "name": folder.name,
            "parent_id": folder.parent_id,
            "user_id": folder.user_id,
            "created_at": folder.created_at.isoformat() if folder.created_at else None,
            "updated_at": folder.updated_at.isoformat() if folder.updated_at else None,
        },
        "subfolders": [
            {
                "id": sf.id,
                "name": sf.name,
                "parent_id": sf.parent_id,
                "user_id": sf.user_id,
                "created_at": sf.created_at.isoformat() if sf.created_at else None,
                "updated_at": sf.updated_at.isoformat() if sf.updated_at else None,
            }
            for sf in subfolders
        ],
        "files": [add_urls_to_file(f) for f in files],
        "parent_path": parent_path,
    }
