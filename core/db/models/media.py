"""core media modellari (ADR-003 / boundary-map).

STRIP: `MediaContent.ratings`/`search_history`/`tags` relationship'lari; `Rating`/`SearchHistory`/`Tag`
klasslari core'ga KIRMAYDI (associations import ham yo'q). Enum ustunlari `create_type=False` — baseline
migratsiya CREATE/DROP TYPE'ni egallaydi. FTS funksional GIN indeks model metadata'sida saqlanadi.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import (
    Enum as SQLEnum,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.db.models.base import AuditMixin, Base
from core.db.models.enums import MediaContentType, MovieFileType


def _enum_values(enum_cls: type[Enum]) -> list[str]:
    """Store the enum `.value` (lowercase, e.g. 'movie'), NOT the member name ('MOVIE').

    SQLAlchemy's default persists the member NAME; without this the ORM would bind 'MOVIE' while the
    baseline migration + DTOs use the lowercase value → invalid-enum error on Postgres. This aligns the
    ORM with the migration (`_enum_types`) and the `content_type: str` schema.
    """
    return [str(m.value) for m in enum_cls]


class MediaContent(Base, AuditMixin):
    """Barcha media kontent (film/serial/multfilm) uchun polimorfik asos model."""

    __tablename__ = "mediacontent"
    # ADR-007: qidiruv barcha dialektlarda substring ILIKE — funksional FTS GIN indeks OLIB TASHLANDI
    # (whole-word/stemmed edi, divergent). Katta katalog perf: opt-in `pg_trgm` trigram indeks (kelajak migratsiya).
    __table_args__ = (
        UniqueConstraint("numeric_id", name="uq_mediacontent_numeric_id"),
        UniqueConstraint("custom_code", name="uq_mediacontent_custom_code"),
        {"comment": "Barcha media kontentlari (filmlar, seriallar, multfilmlar)"},
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True, comment="Noyob IDsi."
    )
    content_type: Mapped[MediaContentType] = mapped_column(
        SQLEnum(
            MediaContentType,
            name="media_content_type_enum",
            create_type=False,
            values_callable=_enum_values,
        ),
        nullable=False,
        comment="Kontent turi (movie/series/cartoon) — polimorfik diskriminator.",
    )
    numeric_id: Mapped[int] = mapped_column(
        Integer, nullable=False, index=True, comment="4-5 xonali noyob sonli kod."
    )
    custom_code: Mapped[str | None] = mapped_column(
        String(50), nullable=True, index=True, comment="Ixtiyoriy matnli kod."
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False, comment="Kontent nomi.")
    description: Mapped[str | None] = mapped_column(Text, nullable=True, comment="Tavsif.")
    telegram_file_id: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="Asosiy media fayl Telegram IDsi."
    )
    file_type: Mapped[MovieFileType | None] = mapped_column(
        SQLEnum(
            MovieFileType,
            name="movie_file_type_enum",
            create_type=False,
            values_callable=_enum_values,
        ),
        default=MovieFileType.VIDEO,
        nullable=True,
        comment="Media fayl turi.",
    )
    rating: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="O'rtacha reyting qiymati (ko'rsatish uchun)."
    )
    views_count: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False, comment="Ko'rishlar soni."
    )
    genre: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="Janr (string; find shu ustundan)."
    )
    release_year: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="Chiqarilgan yil."
    )
    country: Mapped[str | None] = mapped_column(String(100), nullable=True, comment="Mamlakat.")
    thumbnail_file_id: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="Poster/thumbnail Telegram File IDsi."
    )
    poster_url: Mapped[str | None] = mapped_column(
        String(1024),
        nullable=True,
        comment="Poster rasm public URLi (display metadata, stream manbasi EMAS).",
    )
    properties: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, nullable=True, comment="Qo'shimcha dinamik xususiyatlar (JSON)."
    )
    language: Mapped[str] = mapped_column(
        String(50), default="english", nullable=False, comment="Kontent tili (filtr uchun)."
    )
    is_published: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, comment="Nashr etilganmi."
    )

    # IN relationship'lar (ratings/search_history/tags STRIP qilingan)
    episodes: Mapped[list[Episode]] = relationship(
        "Episode", back_populates="series_content", cascade="all, delete-orphan"
    )
    media_files: Mapped[list[MediaFile]] = relationship(
        "MediaFile", back_populates="mediacontent", cascade="all, delete-orphan"
    )

    __mapper_args__ = {
        "polymorphic_identity": MediaContentType.MEDIACONTENT,
        "polymorphic_on": content_type,
    }

    @property
    def is_movie(self) -> bool:
        return self.content_type == MediaContentType.MOVIE

    @property
    def is_series(self) -> bool:
        return self.content_type == MediaContentType.SERIES

    @property
    def is_cartoon(self) -> bool:
        return self.content_type == MediaContentType.CARTOON

    def __repr__(self) -> str:
        return f"<MediaContent(id={self.id}, type='{self.content_type.value}', numeric_id={self.numeric_id}, title='{self.title[:30]}...')>"


class Movie(MediaContent):
    """Film."""

    __tablename__ = "movies"
    __table_args__ = {"comment": "Filmlar"}  # type: ignore[assignment]
    id: Mapped[int] = mapped_column(
        ForeignKey("mediacontent.id", ondelete="CASCADE"), primary_key=True
    )
    __mapper_args__ = {"polymorphic_identity": MediaContentType.MOVIE}


class Series(MediaContent):
    """Serial."""

    __tablename__ = "series"
    __table_args__ = {"comment": "Seriallar"}  # type: ignore[assignment]
    id: Mapped[int] = mapped_column(
        ForeignKey("mediacontent.id", ondelete="CASCADE"), primary_key=True
    )
    season_count: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="Fasllar soni."
    )
    episode_count: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="Epizodlar soni."
    )
    __mapper_args__ = {"polymorphic_identity": MediaContentType.SERIES}


class Cartoon(MediaContent):
    """Multfilm."""

    __tablename__ = "cartoons"
    __table_args__ = {"comment": "Multfilmlar"}  # type: ignore[assignment]
    id: Mapped[int] = mapped_column(
        ForeignKey("mediacontent.id", ondelete="CASCADE"), primary_key=True
    )
    is_animated_series: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, comment="Animatsion serialmi."
    )
    __mapper_args__ = {"polymorphic_identity": MediaContentType.CARTOON}


class MediaFile(Base, AuditMixin):
    """Botga yuklangan media fayllari (watch stream manbasi)."""

    __tablename__ = "media_files"
    __table_args__ = (
        UniqueConstraint("telegram_file_id", name="uq_media_files_telegram_file_id"),
        {"comment": "Botga yuklangan media fayllari"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    telegram_file_id: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="Telegram fayl IDsi."
    )
    file_type: Mapped[MovieFileType] = mapped_column(
        SQLEnum(
            MovieFileType,
            name="movie_file_type_enum",
            create_type=False,
            values_callable=_enum_values,
        ),
        nullable=False,
        comment="Fayl turi.",
    )
    file_size: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True, comment="Fayl hajmi (bayt)."
    )
    file_name: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="Fayl nomi.")
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
        comment="Yuklangan vaqt (UTC).",
    )
    mediacontent_id: Mapped[int | None] = mapped_column(
        ForeignKey("mediacontent.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Tegishli kontent IDsi.",
    )
    mediacontent: Mapped[MediaContent | None] = relationship(
        "MediaContent", back_populates="media_files"
    )

    def __repr__(self) -> str:
        return f"<MediaFile(id={self.id}, file_id='{self.telegram_file_id[:15]}...', type='{self.file_type.value}')>"


class Episode(Base, AuditMixin):
    """Serial/multfilm epizodi (watch)."""

    __tablename__ = "episodes"
    __table_args__ = (
        UniqueConstraint(
            "series_content_id",
            "season_number",
            "episode_number",
            name="uq_series_season_episode_number",
        ),
        {"comment": "Seriallar va multfilmlar uchun epizodlar"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    series_content_id: Mapped[int] = mapped_column(
        ForeignKey("mediacontent.id", ondelete="CASCADE"),
        index=True,
        comment="Tegishli kontent IDsi (serial/multfilm).",
    )
    season_number: Mapped[int] = mapped_column(
        Integer, default=1, nullable=False, comment="Fasl raqami."
    )
    episode_number: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="Epizod tartib raqami."
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False, comment="Epizod nomi.")
    telegram_file_id: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="Epizod fayl Telegram IDsi."
    )
    file_type: Mapped[MovieFileType] = mapped_column(
        SQLEnum(
            MovieFileType,
            name="movie_file_type_enum",
            create_type=False,
            values_callable=_enum_values,
        ),
        default=MovieFileType.VIDEO,
        nullable=False,
        comment="Epizod fayl turi.",
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True, comment="Epizod tavsifi.")

    series_content: Mapped[MediaContent] = relationship("MediaContent", back_populates="episodes")

    def __repr__(self) -> str:
        return f"<Episode(id={self.id}, series_id={self.series_content_id}, S{self.season_number}E{self.episode_number})>"
