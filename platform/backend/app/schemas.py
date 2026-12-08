"""
Pydantic schemas for API request/response validation.
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

# ============== User Schemas ==============


class UserBase(BaseModel):
    telegram_id: int
    username: str | None = None
    first_name: str | None = None
    last_name: str | None = None


class UserCreate(UserBase):
    pass


class UserResponse(UserBase):
    id: int
    created_at: datetime
    last_active: datetime

    model_config = ConfigDict(from_attributes=True)


# ============== Folder Schemas ==============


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


# ============== File Schemas ==============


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


# ============== Watch Progress Schemas ==============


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


# ============== Auth Schemas ==============


class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"  # noqa: S105


class RefreshTokenRequest(BaseModel):
    """Request body for token refresh."""

    refresh_token: str = Field(..., alias="refreshToken")

    model_config = ConfigDict(populate_by_name=True)


class TokenPayload(BaseModel):
    sub: int  # user telegram_id
    exp: datetime


class LoginCodeResponse(BaseModel):
    code: str
    expires_at: datetime


class VerifyCodeRequest(BaseModel):
    code: str


class AuthResponse(Token):
    user: UserResponse


class BotInfoResponse(BaseModel):
    username: str
    name: str | None = None
    server_version: str = "1.0.0"


# Resolve forward references
FolderWithChildren.model_rebuild()
