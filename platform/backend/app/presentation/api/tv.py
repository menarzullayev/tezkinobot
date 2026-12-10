"""
TV-specific API endpoints optimized for Android TV clients.
"""

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.presentation.api.deps.auth_deps import get_current_user
from app.config import get_settings
from app.infrastructure.database import get_db
from app.infrastructure.models import User
from app.modules.storage.infrastructure import filemanager as store
from app.modules.storage.infrastructure import tv as tv_store
from app.modules.storage.infrastructure import files as files_store
from app.modules.storage.presentation.serialize import add_urls_to_file
from app.shared.like import escape_like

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
    continue_watching = await files_store.fetch_continue_watching_files(db, current_user.id, 20)

    # Get recent files
    recent_files = await files_store.fetch_recent_files(db, current_user.id, 20)

    # Get top-level folders
    folders = await store.root_folders(db, current_user.id)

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
    files = await files_store.fetch_continue_watching_files(db, current_user.id, limit)
    return [add_urls_to_file(f) for f in files]


@router.get("/recent", response_model=None)
async def tv_recent_files(
    limit: int = Query(20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Get recently added files for TV."""
    files = await files_store.fetch_recent_files(db, current_user.id, limit)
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
    files = await tv_store.search_files(db, current_user.id, f"%{escape_like(q)}%", limit)

    # Search folders by name
    folders = await tv_store.search_folders(db, current_user.id, f"%{escape_like(q)}%", 20)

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
    folder = await store.owned_folder(db, current_user.id, folder_id)

    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")

    # Get subfolders
    subfolders = await tv_store.subfolders(db, current_user.id, folder_id)

    # Get files in this folder
    files = await tv_store.files_in_folder_of_user(db, current_user.id, folder_id)

    # Build parent path for breadcrumb navigation. AUD-H: fetch the owner's folders ONCE and walk the
    # ancestor chain in memory (was an O(depth) N+1 — one SELECT per ancestor). ORM-typed, dialect-safe.
    parent_path = []
    if folder.parent_id:
        owner_folders = await tv_store.all_folders_of_user(db, folder.user_id)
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
