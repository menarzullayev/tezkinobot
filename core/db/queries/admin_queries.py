"""core admin write layer — katalog kontentini boshqarish (ADR-008).

Transport-mustaqil, audit-decoupled. Admin RBAC platformada (core auth'ni bilmaydi). Delete ORM-level
(dialekt-xavfsiz cascade — episodes/media_files delete-orphan + polimorfik subclass). Read yo'llari default
published-only (ADR-007); bu yerda `include_unpublished=True` bilan draft'lar ham ko'rinadi/boshqariladi.
"""

from typing import Any, Dict, Optional

from sqlalchemy import inspect as sa_inspect
from sqlalchemy.ext.asyncio import AsyncSession

from core.db.models.enums import MediaContentType
from core.db.models.media import Cartoon, MediaContent, Movie, Series
from core.db.queries.media_queries import get_media_content_by_id

_CLASS_BY_TYPE = {
    MediaContentType.MOVIE: Movie,
    MediaContentType.SERIES: Series,
    MediaContentType.CARTOON: Cartoon,
}


# Yozuv-himoyalangan maydonlar (mass-assignment): PK, polimorfik diskriminator, audit ustunlari.
_WRITE_DENYLIST = {"id", "content_type", "created_at", "updated_at", "created_by", "updated_by"}


def _clean_fields(cls: type, fields: Dict[str, Any]) -> Dict[str, Any]:
    """REAL allowlist: faqat `cls`ning USTUNLARI (relationship EMAS) minus denylist, non-None (mass-assignment himoya)."""
    columns: set[str] = set(sa_inspect(cls).mapper.columns.keys())
    allowed = columns - _WRITE_DENYLIST
    return {k: v for k, v in fields.items() if k in allowed and v is not None}


async def create_content(session: AsyncSession, content_type: MediaContentType, fields: Dict[str, Any]) -> MediaContent:
    """Yangi katalog kontenti (content_type → to'g'ri subclass). flush; commit chaqiruvchi zimmasida."""
    cls = _CLASS_BY_TYPE.get(content_type)
    if cls is None:
        raise ValueError(f"content_type must be movie/series/cartoon, got {content_type!r}")
    obj = cls(**_clean_fields(cls, fields))
    session.add(obj)
    await session.flush()
    return obj


async def update_content(session: AsyncSession, content_id: int, fields: Dict[str, Any]) -> Optional[MediaContent]:
    """Mavjud kontentni yangilaydi (faqat `cls`ga tegishli non-None maydonlar). Yo'q bo'lsa None."""
    content = await get_media_content_by_id(session, content_id, include_unpublished=True)
    if content is None:
        return None
    for key, value in _clean_fields(type(content), fields).items():
        setattr(content, key, value)
    await session.flush()
    return content


async def set_published(session: AsyncSession, content_id: int, published: bool) -> Optional[MediaContent]:
    """Kontentni nashr etadi/qaytaradi. Yo'q bo'lsa None."""
    content = await get_media_content_by_id(session, content_id, include_unpublished=True)
    if content is None:
        return None
    content.is_published = published
    await session.flush()
    return content


async def delete_content(session: AsyncSession, content_id: int) -> bool:
    """Kontentni o'chiradi (ORM-level → episodes/media_files + polimorfik subclass cascade). True agar o'chirilgan."""
    content = await get_media_content_by_id(session, content_id, include_unpublished=True)
    if content is None:
        return False
    await session.delete(content)
    await session.flush()
    return True
