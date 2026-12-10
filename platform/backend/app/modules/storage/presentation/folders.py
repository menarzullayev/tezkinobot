"""
Folder management API endpoints.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database import get_db
from app.infrastructure.models import Folder, User
from app.infrastructure.telegram import delete_from_storage_channel
from app.modules.storage.infrastructure import folders as store
from app.presentation.api.deps.auth_deps import get_current_user
from app.schemas import FolderCreate, FolderResponse, FolderUpdate, FolderWithChildren

router = APIRouter(prefix="/folders", tags=["Folders"])


def _to_response(folder: Folder, file_count: int) -> FolderResponse:
    return FolderResponse(
        id=folder.id,
        name=folder.name,
        parent_id=folder.parent_id,
        user_id=folder.user_id,
        created_at=folder.created_at,
        updated_at=folder.updated_at,
        file_count=file_count,
    )


@router.get("", response_model=list[FolderResponse])
async def list_folders(
    parent_id: int | None = Query(None, description="Filter by parent folder ID"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[FolderResponse]:
    """List user's folders optimally."""
    rows = await store.list_children_with_counts(db, current_user.id, parent_id)
    return [_to_response(folder, file_count) for folder, file_count in rows]


@router.get("/tree", response_model=list[FolderWithChildren])
async def get_folder_tree(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Get the complete folder tree for the user optimally."""
    rows = await store.list_all_with_counts(db, current_user.id)

    # Build tree
    folder_map: dict[int, dict[str, Any]] = {}
    for folder, file_count in rows:
        folder_map[folder.id] = {
            "id": folder.id,
            "name": folder.name,
            "parent_id": folder.parent_id,
            "user_id": folder.user_id,
            "created_at": folder.created_at,
            "updated_at": folder.updated_at,
            "file_count": file_count,
            "children": [],
        }

    # Link parents and children
    roots: list[dict[str, Any]] = []
    for folder_data in folder_map.values():
        parent_id = folder_data["parent_id"]
        if parent_id and parent_id in folder_map:
            folder_map[parent_id]["children"].append(folder_data)
        else:
            roots.append(folder_data)

    return roots


@router.get("/{folder_id}", response_model=FolderResponse)
async def get_folder(
    folder_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FolderResponse:
    """Get a specific folder by ID with file count."""
    row = await store.get_with_count(db, current_user.id, folder_id)

    if not row:
        raise HTTPException(status_code=404, detail="Folder not found")

    folder, file_count = row
    return _to_response(folder, file_count)


@router.post("", response_model=FolderResponse, status_code=201)
async def create_folder(
    folder_data: FolderCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FolderResponse:
    """Create a new folder."""
    # Validate parent exists if specified
    if folder_data.parent_id and await store.owned_folder(db, current_user.id, folder_data.parent_id) is None:
        raise HTTPException(status_code=404, detail="Parent folder not found")

    # Check for duplicate name in same parent
    if await store.sibling_name_taken(db, current_user.id, folder_data.parent_id, folder_data.name):
        raise HTTPException(status_code=400, detail="Folder with this name already exists")

    folder = Folder(
        user_id=current_user.id,
        name=folder_data.name,
        parent_id=folder_data.parent_id,
    )
    await store.add_folder_and_commit(db, folder)

    return _to_response(folder, 0)


@router.patch("/{folder_id}", response_model=FolderResponse)
async def update_folder(
    folder_id: int,
    update_data: FolderUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FolderResponse:
    """Update a folder (rename, move)."""
    folder = await store.owned_folder(db, current_user.id, folder_id)

    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")

    # Update fields
    if update_data.name is not None:
        folder.name = update_data.name
    if update_data.parent_id is not None:
        # Prevent moving folder into itself
        if update_data.parent_id == folder_id:
            raise HTTPException(status_code=400, detail="Cannot move folder into itself")

        # Verify target parent folder belongs to current user (security check)
        if update_data.parent_id != 0 and await store.owned_folder(db, current_user.id, update_data.parent_id) is None:
            raise HTTPException(status_code=404, detail="Parent folder not found")
        # A folder cannot move into its own subtree: that would make a cycle in the parent chain.
        if update_data.parent_id != 0 and update_data.parent_id in await store.descendant_folder_ids(db, folder_id):
            raise HTTPException(status_code=400, detail="Cannot move a folder into its own subfolder")

        folder.parent_id = update_data.parent_id if update_data.parent_id != 0 else None

    await store.commit_and_refresh(db, folder)

    # AUD-D: DIRECT file count (files in this folder only) — consistent with list_folders / get_folder,
    # which also count only direct children. (Previously this used a recursive count -> same folder
    # reported different file_count depending on the endpoint.)
    file_count = await store.direct_file_count(db, folder.id)

    return _to_response(folder, file_count)


@router.delete("/{folder_id}", response_model=None)
async def delete_folder(
    folder_id: int,
    move_files_to: int | None = Query(None, description="Move files to this folder ID (null = root)"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Delete a folder. Files can be moved to another folder or deleted."""
    folder = await store.owned_folder(db, current_user.id, folder_id)

    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")

    # All folder IDs in the subtree (root + descendants) — files live here.
    folder_ids = await store.descendant_folder_ids(db, folder_id)

    if move_files_to is not None:
        # AUD-C: reparent EVERY file under the folder (root + subfolders) to the target — not just
        # direct children. Previously nested files were orphaned to root via ondelete=SET NULL.
        target = move_files_to if move_files_to != 0 else None
        if target is not None:
            if target in folder_ids:
                raise HTTPException(status_code=400, detail="Cannot move files into a folder being deleted")
            if await store.owned_folder(db, current_user.id, target) is None:
                raise HTTPException(status_code=404, detail="Target folder not found")
        await store.reparent_files(db, folder_ids, target)
    else:
        # Recursive delete of files in this folder AND subfolders (from Telegram + DB).
        if folder_ids:
            files_to_delete = await store.files_in_folders(db, folder_ids)
            message_ids = [f.channel_message_id for f in files_to_delete if f.channel_message_id]
            # Chunk into batches of 100 to avoid Telegram limits/errors
            chunk_size = 100
            for i in range(0, len(message_ids), chunk_size):
                await delete_from_storage_channel(message_ids[i : i + chunk_size])
            await store.delete_files_in_folders(db, folder_ids)

    # Delete folder (cascade will handle child folders)
    await store.delete_folder_row(db, folder)
    await db.commit()

    return {"message": "Folder deleted successfully"}


@router.post("/batch-delete", response_model=None)
async def batch_delete_folders(
    folder_ids: list[int],
    move_files_to: int | None = Query(None, description="Move files to this folder ID (null = delete files)"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Delete multiple folders. Files can be moved to another folder (0 = root) or deleted."""
    # Fetch all folders
    folders = await store.owned_folders_by_ids(db, current_user.id, folder_ids)

    if not folders:
        return {"message": "No folders found to delete"}

    # All folder IDs in every subtree (roots + descendants) — files live here (DRY: same helper as delete_folder).
    affected: set[int] = set()
    for folder in folders:
        affected.update(await store.descendant_folder_ids(db, folder.id))
    ids = list(affected)

    if move_files_to is not None:
        # Reparent EVERY file under the deleted folders (root + subfolders) to the target — mirrors
        # delete_folder. Prevents data loss when the UI promises "files moved to root".
        target = move_files_to if move_files_to != 0 else None
        if target is not None:
            if target in affected:
                raise HTTPException(status_code=400, detail="Cannot move files into a folder being deleted")
            if await store.owned_folder(db, current_user.id, target) is None:
                raise HTTPException(status_code=404, detail="Target folder not found")
        if ids:
            await store.reparent_files(db, ids, target)
    elif ids:
        # Recursive delete of files in all these folders (from Telegram + DB).
        files_to_delete = await store.files_in_folders(db, ids)
        message_ids = [f.channel_message_id for f in files_to_delete if f.channel_message_id]
        # Chunk into batches of 100 (consistent with delete_folder — avoids Telegram limits)
        chunk_size = 100
        for i in range(0, len(message_ids), chunk_size):
            await delete_from_storage_channel(message_ids[i : i + chunk_size])
        await store.delete_files_in_folders(db, ids)

    for folder in folders:
        await store.delete_folder_row(db, folder)

    await db.commit()

    return {"message": f"Deleted {len(folders)} folders and their content"}


@router.post("/batch-move", response_model=None)
async def batch_move_folders(
    move_data: dict[str, Any],
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Move multiple folders to another folder."""
    folder_ids = move_data.get("ids", [])
    target_id = move_data.get("folder_id")

    if target_id == 0:
        target_id = None

    # Prevent moving folder into itself
    if target_id in folder_ids:
        raise HTTPException(status_code=400, detail="Cannot move a folder into itself")

    # Verify target parent folder belongs to user
    if target_id is not None and await store.owned_folder(db, current_user.id, target_id) is None:
        raise HTTPException(status_code=404, detail="Target parent folder not found")
    # Same rule as PATCH: no moved folder may end up inside its own subtree.
    if target_id is not None:
        for moved_id in folder_ids:
            if target_id in await store.descendant_folder_ids(db, moved_id):
                raise HTTPException(status_code=400, detail="Cannot move a folder into its own subfolder")

    # Update folders
    await store.set_parent_of_folders(db, current_user.id, folder_ids, target_id)

    await db.commit()
    return {"message": f"Moved {len(folder_ids)} folders"}
