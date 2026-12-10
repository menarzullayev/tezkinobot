"""
File management API endpoints.
"""

import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.infrastructure.database import get_db
from app.infrastructure.models import User, WatchProgress
from app.infrastructure.telegram import delete_from_storage_channel
from app.modules.storage.infrastructure import files as store
from app.modules.storage.infrastructure import folders as folder_store
from app.presentation.api.deps.auth_deps import get_current_user
from app.schemas import FileListResponse, FileResponse, FileUpdate, WatchProgressUpdate
from app.services import (
    add_urls_to_file,
    fetch_continue_watching_files,
    fetch_recent_files,
    sanitize_filename,
)

router = APIRouter(prefix="/files", tags=["Files"])
settings = get_settings()


@router.get("", response_model=FileListResponse)
async def list_files(
    folder_id: int | None = Query(None, description="Filter by folder ID (null for root)"),
    file_type: str | None = Query(None, description="Filter by file type"),
    search: str | None = Query(None, description="Search by filename"),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FileListResponse:
    """List user's files with optional filtering."""
    total, files = await store.list_page(db, current_user.id, folder_id, file_type, search, page, per_page)

    return FileListResponse(
        files=[FileResponse(**add_urls_to_file(f)) for f in files],
        total=total,
        page=page,
        per_page=per_page,
    )


@router.get("/recent", response_model=FileListResponse)
async def get_recent_files(
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FileListResponse:
    """Get recently added files across all folders."""
    files = await fetch_recent_files(db, current_user.id, limit)

    return FileListResponse(
        files=[FileResponse(**add_urls_to_file(f)) for f in files],
        total=len(files),
        page=1,
        per_page=limit,
    )


@router.get("/continue-watching", response_model=FileListResponse)
async def get_continue_watching(
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FileListResponse:
    """Get files with watch progress."""
    files = await fetch_continue_watching_files(db, current_user.id, limit)

    return FileListResponse(
        files=[FileResponse(**add_urls_to_file(f)) for f in files],
        total=len(files),
        page=1,
        per_page=limit,
    )


@router.get("/storage", response_model=dict)
async def get_storage_stats(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Get total storage usage."""
    total_size = await store.total_size(db, current_user.id)

    return {
        "total_size": total_size,
        "limit": -1,  # Unlimited
    }


@router.get("/{file_id}", response_model=FileResponse)
async def get_file(
    file_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FileResponse:
    """Get a specific file by ID."""
    file = await store.own_file(db, current_user.id, file_id)

    if not file:
        raise HTTPException(status_code=404, detail="File not found")

    return FileResponse(**add_urls_to_file(file))


@router.patch("/{file_id}", response_model=FileResponse)
async def update_file(
    file_id: int,
    update_data: FileUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FileResponse:
    """Update file metadata (rename, move to folder)."""
    file = await store.own_file_plain(db, current_user.id, file_id)

    if not file:
        raise HTTPException(status_code=404, detail="File not found")

    # Update fields
    if update_data.file_name is not None:
        file.file_name = sanitize_filename(update_data.file_name)
    if update_data.folder_id is not None:
        target_folder_id = update_data.folder_id if update_data.folder_id != 0 else None
        # IDOR guard: verify the target folder belongs to current_user before moving into it
        # (mirrors batch_move_files). Without this a user could move a file into another user's folder.
        if (
            target_folder_id is not None
            and await folder_store.owned_folder(db, current_user.id, target_folder_id) is None
        ):
            raise HTTPException(status_code=404, detail="Target folder not found")
        file.folder_id = target_folder_id

    await db.commit()

    # Re-fetch with relationships
    file = await store.file_with_progress(db, file_id)

    return FileResponse(**add_urls_to_file(file))


@router.delete("/{file_id}", response_model=None)
async def delete_file(
    file_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Delete a file from database and Telegram channel."""
    file = await store.own_file_plain(db, current_user.id, file_id)

    if not file:
        raise HTTPException(status_code=404, detail="File not found")

    # Delete from Telegram storage channel
    await delete_from_storage_channel(file.channel_message_id)

    # Delete from database
    await store.delete_row(db, file)
    await db.commit()

    return {"message": "File deleted successfully"}


@router.post("/batch-delete", response_model=None)
async def batch_delete_files(
    file_ids: list[int],
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Delete multiple files."""
    # Fetch all files
    files = await store.own_files_by_ids(db, current_user.id, file_ids)

    if not files:
        return {"message": "No files found to delete"}

    # Collect message IDs for Telegram deletion
    msg_ids = [f.channel_message_id for f in files]

    # Delete from Telegram (batch)
    if msg_ids:
        await delete_from_storage_channel(msg_ids)

    # Delete from DB
    for file in files:
        await store.delete_row(db, file)

    await db.commit()

    return {"message": f"Deleted {len(files)} files"}


@router.post("/{file_id}/progress", response_model=None)
@router.put("/{file_id}/progress", response_model=None)
async def update_progress(
    file_id: int,
    progress: WatchProgressUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> WatchProgress:
    """Update watch progress. Supports both POST and PUT."""
    # Read the id before any commit or rollback: a rollback expires the ORM user object, and reading it
    # afterwards lazy-loads outside the greenlet (MissingGreenlet).
    user_id = current_user.id
    # Check file exists
    file = await store.own_file_plain(db, current_user.id, file_id)
    if not file:
        raise HTTPException(status_code=404, detail="File not found")

    # Get or create progress
    watch_progress = await store.own_progress(db, current_user.id, file_id)

    if watch_progress:
        watch_progress.position = progress.position
        if progress.duration:
            watch_progress.duration = int(progress.duration)
        await db.commit()
    else:
        watch_progress = WatchProgress(
            user_id=user_id,
            file_id=file_id,
            position=progress.position,
            duration=int(progress.duration) if progress.duration else None,
            completed=False,
        )
        db.add(watch_progress)
        try:
            await db.commit()
        except IntegrityError:
            # A concurrent first-write won the unique (user_id, file_id) race (audit G): reload + update
            # instead of 500-ing on idx_watch_user_file.
            await db.rollback()
            watch_progress = await store.progress_row_after_race(db, user_id, file_id)
            watch_progress.position = progress.position
            if progress.duration:
                watch_progress.duration = int(progress.duration)
            await db.commit()
    await db.refresh(watch_progress)
    return watch_progress


@router.get("/{file_id}/progress", response_model=None)
async def get_progress(
    file_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Get watch progress for a file."""
    progress = await store.own_progress(db, current_user.id, file_id)

    if not progress:
        return {"position": 0, "duration": 0, "completed": False}

    return {
        "position": progress.position,
        "duration": progress.duration or 0,
        "completed": progress.completed,
    }


@router.post("/{file_id}/share", response_model=FileResponse)
async def share_file(
    file_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FileResponse:
    """Generate a permanent public link for the file."""
    file = await store.own_file(db, current_user.id, file_id)

    if not file:
        raise HTTPException(status_code=404, detail="File not found")

    # Generate hash if not exists or regenerate
    # Using 16 bytes = 32 hex chars
    file.public_hash = secrets.token_hex(16)

    await db.commit()

    # Re-fetch with relationships
    file = await store.file_with_progress(db, file_id)

    return FileResponse(**add_urls_to_file(file))


@router.delete("/{file_id}/share", response_model=FileResponse)
async def revoke_share(
    file_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FileResponse:
    """Revoke the public link for the file."""
    file = await store.own_file(db, current_user.id, file_id)

    if not file:
        raise HTTPException(status_code=404, detail="File not found")

    file.public_hash = None

    await db.commit()

    # Re-fetch with relationships
    file = await store.file_with_progress(db, file_id)

    return FileResponse(**add_urls_to_file(file))


@router.post("/batch-move", response_model=None)
async def batch_move_files(
    move_data: dict[str, Any],
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Move multiple files to a folder."""
    file_ids = move_data.get("ids", [])
    folder_id = move_data.get("folder_id")

    if folder_id == 0:
        folder_id = None

    # Verify target folder belongs to user
    if folder_id is not None and await folder_store.owned_folder(db, current_user.id, folder_id) is None:
        raise HTTPException(status_code=404, detail="Target folder not found")

    # Update files
    await store.reparent_files(db, current_user.id, file_ids, folder_id)

    await db.commit()
    return {"message": f"Moved {len(file_ids)} files"}
