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


class MediaContentCreate(CoreBaseSchema):
    """Admin: yangi katalog kontenti (ADR-008). Subclass maydonlari noto'g'ri tur uchun e'tiborsiz qoldiriladi."""

    content_type: str  # movie | series | cartoon
    numeric_id: int
    title: str
    custom_code: Optional[str] = None
    description: Optional[str] = None
    rating: Optional[float] = None
    genre: Optional[str] = None
    release_year: Optional[int] = None
    country: Optional[str] = None
    thumbnail_file_id: Optional[str] = None
    language: str = "english"
    is_published: bool = False
    # subclass-specific
    season_count: Optional[int] = None
    episode_count: Optional[int] = None
    is_animated_series: Optional[bool] = None


class MediaContentUpdate(CoreBaseSchema):
    """Admin: kontentni yangilash — barcha maydon optional (faqat berilganlar o'zgaradi)."""

    title: Optional[str] = None
    custom_code: Optional[str] = None
    description: Optional[str] = None
    rating: Optional[float] = None
    genre: Optional[str] = None
    release_year: Optional[int] = None
    country: Optional[str] = None
    thumbnail_file_id: Optional[str] = None
    language: Optional[str] = None
    is_published: Optional[bool] = None
    season_count: Optional[int] = None
    episode_count: Optional[int] = None
    is_animated_series: Optional[bool] = None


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
