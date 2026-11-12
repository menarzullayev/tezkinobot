"""core content DTO'lari (find/watch). ORM-mode; transport (FastAPI) javob konvertlari YO'Q (ADR-003)."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class CoreBaseSchema(BaseModel):
    """ORM-mode asos schema."""

    model_config = ConfigDict(from_attributes=True)


class MediaContentRead(CoreBaseSchema):
    """Kontent read DTO — find/watch natijalarini serializatsiya qilish uchun."""

    id: int
    content_type: str
    numeric_id: int
    custom_code: str | None = None
    title: str
    description: str | None = None
    # NOTE: raw watch-source `telegram_file_id` is intentionally NEVER serialized on any public DTO (security).
    # The catalog is public (ADR-009) and the client watches via the ticket/stream path, which resolves the
    # source server-side — so neither the content level NOR MediaContentDetail.media_files/episodes expose it.
    # thumbnail_file_id below is a poster image (display), not a stream source; poster_url likewise is a public
    # display image URL (safe to expose), NOT a watch handle.
    file_type: str | None = None
    rating: float | None = None
    views_count: int
    genre: str | None = None
    release_year: int | None = None
    country: str | None = None
    thumbnail_file_id: str | None = None
    poster_url: str | None = None
    language: str
    is_published: bool
    # Rich crawl metadata (director/actors/screenshots/likes/…) — optional JSON bag.
    properties: dict[str, Any] | None = None


class EpisodeRead(CoreBaseSchema):
    """Epizod read DTO (public detail). Raw `telegram_file_id` EXCLUDED — watch resolves the source
    server-side via the ticket path, never client-side (security; ADR-009 public catalog)."""

    id: int
    series_content_id: int
    season_number: int
    episode_number: int
    title: str
    file_type: str


class MediaContentCreate(CoreBaseSchema):
    """Admin: yangi katalog kontenti (ADR-008). `extra=forbid` — noma'lum maydonlar 422 (mass-assignment himoya).

    Subclass maydonlari (season_count/…) noto'g'ri tur uchun core write qatlamida e'tiborsiz qoldiriladi.
    """

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    content_type: str  # movie | series | cartoon
    numeric_id: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=255)
    custom_code: str | None = Field(default=None, max_length=50)
    description: str | None = None
    rating: float | None = Field(default=None, ge=0, le=10)
    genre: str | None = Field(default=None, max_length=100)
    release_year: int | None = Field(default=None, ge=1888, le=2100)
    country: str | None = Field(default=None, max_length=100)
    thumbnail_file_id: str | None = Field(default=None, max_length=255)
    poster_url: str | None = Field(default=None, max_length=1024)
    language: str = Field(default="english", max_length=50)
    is_published: bool = False
    properties: dict[str, Any] | None = None
    # subclass-specific
    season_count: int | None = Field(default=None, ge=0)
    episode_count: int | None = Field(default=None, ge=0)
    is_animated_series: bool | None = None


class MediaContentUpdate(CoreBaseSchema):
    """Admin: kontentni yangilash — barcha maydon optional (faqat berilganlar o'zgaradi). `extra=forbid`."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=255)
    custom_code: str | None = Field(default=None, max_length=50)
    description: str | None = None
    rating: float | None = Field(default=None, ge=0, le=10)
    genre: str | None = Field(default=None, max_length=100)
    release_year: int | None = Field(default=None, ge=1888, le=2100)
    country: str | None = Field(default=None, max_length=100)
    thumbnail_file_id: str | None = Field(default=None, max_length=255)
    poster_url: str | None = Field(default=None, max_length=1024)
    language: str | None = Field(default=None, max_length=50)
    is_published: bool | None = None
    properties: dict[str, Any] | None = None
    season_count: int | None = Field(default=None, ge=0)
    episode_count: int | None = Field(default=None, ge=0)
    is_animated_series: bool | None = None


class MediaFileRead(CoreBaseSchema):
    """Media fayl read DTO (public detail — metadata only). Raw `telegram_file_id` EXCLUDED: the client never
    receives the stream handle; watch resolves it server-side via the ticket path (security; ADR-009)."""

    id: int
    file_type: str
    file_size: int | None = None
    file_name: str | None = None


class MediaContentDetail(MediaContentRead):
    """Kontent to'liq DTO — epizodlar (serial/multfilm) + media fayllar (watch) bilan."""

    episodes: list[EpisodeRead] = []
    media_files: list[MediaFileRead] = []
