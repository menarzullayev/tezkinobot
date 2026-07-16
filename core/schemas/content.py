"""core content DTO'lari (find/watch). ORM-mode; transport (FastAPI) javob konvertlari YO'Q (ADR-003)."""

from typing import List, Optional

from pydantic import BaseModel, ConfigDict


class CoreBaseSchema(BaseModel):
    """ORM-mode asos schema."""

    model_config = ConfigDict(from_attributes=True)


class MediaContentRead(CoreBaseSchema):
    """Kontent read DTO — find/watch natijalarini serializatsiya qilish uchun."""

    id: int
    content_type: str
    numeric_id: int
    custom_code: Optional[str] = None
    title: str
    description: Optional[str] = None
    # NOTE: raw watch-source `telegram_file_id` intentionally NOT serialized at the content level (security
    # review) — sources are surfaced only via MediaContentDetail.media_files, and streaming must be
    # ticket-gated. thumbnail_file_id below is a poster image (display), not a stream source.
    file_type: Optional[str] = None
    rating: Optional[float] = None
    views_count: int
    genre: Optional[str] = None
    release_year: Optional[int] = None
    country: Optional[str] = None
    thumbnail_file_id: Optional[str] = None
    language: str
    is_published: bool


class EpisodeRead(CoreBaseSchema):
    """Epizod read DTO (watch)."""

    id: int
    series_content_id: int
    season_number: int
    episode_number: int
    title: str
    telegram_file_id: str
    file_type: str


class MediaFileRead(CoreBaseSchema):
    """Media fayl read DTO (watch stream manbasi)."""

    id: int
    telegram_file_id: str
    file_type: str
    file_size: Optional[int] = None
    file_name: Optional[str] = None


class MediaContentDetail(MediaContentRead):
    """Kontent to'liq DTO — epizodlar (serial/multfilm) + media fayllar (watch) bilan."""

    episodes: List[EpisodeRead] = []
    media_files: List[MediaFileRead] = []
