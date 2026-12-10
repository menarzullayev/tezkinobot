"""Identity API schemas: user, tokens, login codes and the bot info response."""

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


# ============== File Schemas ==============


# ============== Watch Progress Schemas ==============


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
