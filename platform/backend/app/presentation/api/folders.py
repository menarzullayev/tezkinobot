"""
Folder management API endpoints.
"""

from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.presentation.api.deps.auth_deps import get_current_user
from app.infrastructure.database import get_db
from app.infrastructure.models import File, Folder, User
from app.schemas import FolderCreate, FolderResponse, FolderUpdate, FolderWithChildren
from app.infrastructure.telegram import delete_from_storage_channel

router = APIRouter(prefix="/folders", tags=["Folders"])


async def _descendant_folder_ids(db: AsyncSession, root_id: int) -> list[int]:
    """Root folder + barcha ost-papka IDlari (rekursiv CTE). DRY: move+delete ishlatadi.

    Postgres va SQLite'da test qilingan. Rekursiv CTE MySQL **8.0+** talab qiladi va MariaDB'da jim
    ishlamaydi — MySQL baribir qo'llab-quvvatlanmaydi (2026-07-20 audit).
    """
    query = text(
        """
        WITH RECURSIVE subfolders AS (
            SELECT id FROM folders WHERE id = :root_id
            UNION ALL
            SELECT f.id FROM folders f INNER JOIN subfolders sf ON f.parent_id = sf.id
        )
        SELECT id FROM subfolders
        """
    )
    return list((await db.execute(query, {"root_id": root_id})).scalars().all())


@router.get("", response_model=list[FolderResponse])
async def list_folders(
    parent_id: int | None = Query(None, description="Filter by parent folder ID"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[FolderResponse]:
    """List user's folders optimally."""
    # Select folder and count of files in one query
    stmt = (
        select(Folder, func.count(File.id).label("file_count"))
        .outerjoin(File, File.folder_id == Folder.id)
        .where(Folder.user_id == current_user.id)
        .group_by(Folder.id)
        .order_by(Folder.name)
    )

    if parent_id is not None:
        stmt = stmt.where(Folder.parent_id == parent_id)
    else:
        stmt = stmt.where(Folder.parent_id.is_(None))

    result = await db.execute(stmt)
    rows = result.all()

    return [
        FolderResponse(
            id=folder.id,
            name=folder.name,
            parent_id=folder.parent_id,
            user_id=folder.user_id,
            created_at=folder.created_at,
            updated_at=folder.updated_at,
            file_count=file_count,
        )
        for folder, file_count in rows
    ]


@router.get("/tree", response_model=list[FolderWithChildren])
async def get_folder_tree(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Get the complete folder tree for the user optimally."""
    # Get all folders with counts in one query
    stmt = (
        select(Folder, func.count(File.id).label("file_count"))
        .outerjoin(File, File.folder_id == Folder.id)
        .where(Folder.user_id == current_user.id)
        .group_by(Folder.id)
        .order_by(Folder.name)
    )

    result = await db.execute(stmt)
    rows = result.all()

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
    stmt = (
        select(Folder, func.count(File.id).label("file_count"))
        .outerjoin(File, File.folder_id == Folder.id)
        .where(Folder.id == folder_id, Folder.user_id == current_user.id)
        .group_by(Folder.id)
    )

    result = await db.execute(stmt)
    row = result.first()

    if not row:
        raise HTTPException(status_code=404, detail="Folder not found")

    folder, file_count = row

    return FolderResponse(
        id=folder.id,
        name=folder.name,
        parent_id=folder.parent_id,
        user_id=folder.user_id,
        created_at=folder.created_at,
        updated_at=folder.updated_at,
        file_count=file_count,
    )


@router.post("", response_model=FolderResponse, status_code=201)
async def create_folder(
    folder_data: FolderCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FolderResponse:
    """Create a new folder."""
    # Validate parent exists if specified
    if folder_data.parent_id:
        parent_result = await db.execute(
            select(Folder).where(Folder.id == folder_data.parent_id, Folder.user_id == current_user.id)
        )
        if not parent_result.scalar_one_or_none():
            raise HTTPException(status_code=404, detail="Parent folder not found")

    # Check for duplicate name in same parent
    existing = await db.execute(
        select(Folder).where(
            Folder.user_id == current_user.id,
            Folder.parent_id == folder_data.parent_id,
            Folder.name == folder_data.name,
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Folder with this name already exists")

    folder = Folder(
        user_id=current_user.id,
        name=folder_data.name,
        parent_id=folder_data.parent_id,
    )
    db.add(folder)
    await db.commit()
    await db.refresh(folder)

    return FolderResponse(
        id=folder.id,
        name=folder.name,
        parent_id=folder.parent_id,
        user_id=folder.user_id,
        created_at=folder.created_at,
        updated_at=folder.updated_at,
        file_count=0,
    )


@router.patch("/{folder_id}", response_model=FolderResponse)
async def update_folder(
    folder_id: int,
    update_data: FolderUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FolderResponse:
    """Update a folder (rename, move)."""
    result = await db.execute(select(Folder).where(Folder.id == folder_id, Folder.user_id == current_user.id))
    folder = result.scalar_one_or_none()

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
        if update_data.parent_id != 0:
            parent_check = await db.execute(
                select(Folder).where(
                    Folder.id == update_data.parent_id,
                    Folder.user_id == current_user.id,
                )
            )
            if not parent_check.scalar_one_or_none():
                raise HTTPException(status_code=404, detail="Parent folder not found")

        folder.parent_id = update_data.parent_id if update_data.parent_id != 0 else None

    await db.commit()
    await db.refresh(folder)

    # AUD-D: DIRECT file count (files in this folder only) — consistent with list_folders / get_folder,
    # which also count only direct children. (Previously this used a recursive count -> same folder
    # reported different file_count depending on the endpoint.)
    file_count = (await db.execute(select(func.count(File.id)).where(File.folder_id == folder.id))).scalar() or 0

    return FolderResponse(
        id=folder.id,
        name=folder.name,
        parent_id=folder.parent_id,
        user_id=folder.user_id,
        created_at=folder.created_at,
        updated_at=folder.updated_at,
        file_count=file_count,
    )


@router.delete("/{folder_id}", response_model=None)
async def delete_folder(
    folder_id: int,
    move_files_to: int | None = Query(None, description="Move files to this folder ID (null = root)"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Delete a folder. Files can be moved to another folder or deleted."""
    result = await db.execute(select(Folder).where(Folder.id == folder_id, Folder.user_id == current_user.id))
    folder = result.scalar_one_or_none()

    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")

    # All folder IDs in the subtree (root + descendants) — files live here.
    folder_ids = await _descendant_folder_ids(db, folder_id)

    if move_files_to is not None:
        # AUD-C: reparent EVERY file under the folder (root + subfolders) to the target — not just
        # direct children. Previously nested files were orphaned to root via ondelete=SET NULL.
        target = move_files_to if move_files_to != 0 else None
        if target is not None:
            if target in folder_ids:
                raise HTTPException(status_code=400, detail="Cannot move files into a folder being deleted")
            owns_target = (
                await db.execute(select(Folder).where(Folder.id == target, Folder.user_id == current_user.id))
            ).scalar_one_or_none()
            if not owns_target:
                raise HTTPException(status_code=404, detail="Target folder not found")
        await db.execute(update(File).where(File.folder_id.in_(folder_ids)).values(folder_id=target))
    else:
        # Recursive delete of files in this folder AND subfolders (from Telegram + DB).
        if folder_ids:
            files_to_delete = (await db.execute(select(File).where(File.folder_id.in_(folder_ids)))).scalars().all()
            message_ids = [f.channel_message_id for f in files_to_delete if f.channel_message_id]
            # Chunk into batches of 100 to avoid Telegram limits/errors
            chunk_size = 100
            for i in range(0, len(message_ids), chunk_size):
                await delete_from_storage_channel(message_ids[i : i + chunk_size])
            await db.execute(delete(File).where(File.folder_id.in_(folder_ids)))

    # Delete folder (cascade will handle child folders)
    await db.delete(folder)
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
    result = await db.execute(select(Folder).where(Folder.id.in_(folder_ids), Folder.user_id == current_user.id))
    folders = result.scalars().all()

    if not folders:
        return {"message": "No folders found to delete"}

    # All folder IDs in every subtree (roots + descendants) — files live here (DRY: same helper as delete_folder).
    affected: set[int] = set()
    for folder in folders:
        affected.update(await _descendant_folder_ids(db, folder.id))
    ids = list(affected)

    if move_files_to is not None:
        # Reparent EVERY file under the deleted folders (root + subfolders) to the target — mirrors
        # delete_folder. Prevents data loss when the UI promises "files moved to root".
        target = move_files_to if move_files_to != 0 else None
        if target is not None:
            if target in affected:
                raise HTTPException(status_code=400, detail="Cannot move files into a folder being deleted")
            owns_target = (
                await db.execute(select(Folder).where(Folder.id == target, Folder.user_id == current_user.id))
            ).scalar_one_or_none()
            if not owns_target:
                raise HTTPException(status_code=404, detail="Target folder not found")
        if ids:
            await db.execute(update(File).where(File.folder_id.in_(ids)).values(folder_id=target))
    elif ids:
        # Recursive delete of files in all these folders (from Telegram + DB).
        files_to_delete = (await db.execute(select(File).where(File.folder_id.in_(ids)))).scalars().all()
        message_ids = [f.channel_message_id for f in files_to_delete if f.channel_message_id]
        # Chunk into batches of 100 (consistent with delete_folder — avoids Telegram limits)
        chunk_size = 100
        for i in range(0, len(message_ids), chunk_size):
            await delete_from_storage_channel(message_ids[i : i + chunk_size])
        await db.execute(delete(File).where(File.folder_id.in_(ids)))

    for folder in folders:
        await db.delete(folder)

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
    if target_id is not None:
        parent_check = await db.execute(select(Folder).where(Folder.id == target_id, Folder.user_id == current_user.id))
        if not parent_check.scalar_one_or_none():
            raise HTTPException(status_code=404, detail="Target parent folder not found")

    # Update folders
    from sqlalchemy import update

    await db.execute(
        update(Folder).where(Folder.id.in_(folder_ids), Folder.user_id == current_user.id).values(parent_id=target_id)
    )

    await db.commit()
    return {"message": f"Moved {len(folder_ids)} folders"}
