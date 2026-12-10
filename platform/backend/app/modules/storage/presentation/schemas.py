"""Storage API schemas: folders, files and watch progress (request and response models)."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class FolderBase(BaseModel):
    name: str
    parent_id: int | None = None


class FolderCreate(FolderBase):
    pass


class FolderUpdate(BaseModel):
    name: str | None = None
    parent_id: int | None = None


class FolderResponse(FolderBase):
    id: int
    user_id: int
    created_at: datetime
    updated_at: datetime
    file_count: int = 0

    model_config = ConfigDict(from_attributes=True)


class FolderWithChildren(FolderResponse):
    children: list[FolderWithChildren] = []


class FileBase(BaseModel):
    file_name: str
    file_size: int
    mime_type: str | None = None
    file_type: str  # video, audio, document, image
    duration: float | None = None
    width: int | None = None
    height: int | None = None


class FileCreate(FileBase):
    file_id: str
    file_unique_id: str
    channel_message_id: int
    thumbnail_file_id: str | None = None
    folder_id: int | None = None


class FileUpdate(BaseModel):
    file_name: str | None = None
    folder_id: int | None = None


class FileResponse(FileBase):
    id: int
    user_id: int
    folder_id: int | None = None
    file_id: str
    file_unique_id: str
    created_at: datetime
    updated_at: datetime
    thumbnail_url: str | None = None
    stream_url: str | None = None
    download_url: str | None = None
    public_hash: str | None = None
    public_stream_url: str | None = None
    last_pos: int = 0

    model_config = ConfigDict(from_attributes=True)


class FileListResponse(BaseModel):
    files: list[FileResponse]
    total: int
    page: int
    per_page: int


class WatchProgressBase(BaseModel):
    position: int
    duration: float | None = None
    completed: bool = False


class WatchProgressUpdate(BaseModel):
    position: int
    duration: float | None = None


class WatchProgressResponse(WatchProgressBase):
    id: int
    file_id: int
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


# Resolve forward references
FolderWithChildren.model_rebuild()
