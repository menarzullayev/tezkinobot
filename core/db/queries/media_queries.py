"""core media find/watch query'lari (ADR-003 / boundary-map).

Legacy `media_queries`'dan find/watch READ yo'llari — **audit-decoupled**: `handle_query_exception`/
`add_audit_log_transactional`/audit importlari OLIB TASHLANGAN, xatolar bare `raise` bilan chiqadi
(yangi exception taksonomiyasi shart emas). aiogram/fastapi yo'q. Admin CRUD (add/update/
delete) — OUT, bu yerda yo'q.
"""

from typing import Any, List, Optional

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload, with_polymorphic

from core.db.models.enums import MediaContentType
from core.db.models.media import Cartoon, MediaContent, Movie, Series


def _apply_filters(
    stmt,
    content_type: Optional[MediaContentType],
    min_rating: Optional[float],
    min_views: Optional[int],
    genre: Optional[str],
    release_year: Optional[int],
    country: Optional[str],
    language: Optional[str],
):
    if content_type:
        stmt = stmt.where(MediaContent.content_type == content_type)
    if min_rating is not None:
        stmt = stmt.where(MediaContent.rating >= min_rating)
    if min_views is not None:
        stmt = stmt.where(MediaContent.views_count >= min_views)
    if genre:
        stmt = stmt.where(MediaContent.genre.ilike(f"%{genre}%"))
    if release_year is not None:
        stmt = stmt.where(MediaContent.release_year == release_year)
    if country:
        stmt = stmt.where(MediaContent.country.ilike(f"%{country}%"))
    if language:
        stmt = stmt.where(MediaContent.language == language)
    return stmt


def _apply_sort(stmt, sort_by: Optional[str], sort_order: str):
    col: Any
    if sort_by == "rating":
        col = MediaContent.rating
    elif sort_by == "views_count":
        col = MediaContent.views_count
    else:
        col = MediaContent.created_at
    # nulls_last: unrated (NULL rating) kontent hech qachon "top" bo'lib chiqmasin — Postgres DESC default'i
    # NULLS FIRST edi (audit finding E). views_count/created_at NOT NULL, shu sabab bu ular uchun no-op.
    ordering = col.desc() if sort_order == "desc" else col.asc()
    return stmt.order_by(ordering.nulls_last())


async def get_media_content_by_numeric_id(session: AsyncSession, numeric_id: int) -> Optional[MediaContent]:
    """Raqamli kod bo'yicha kontent (find — numeric-code seam)."""
    result = await session.execute(select(MediaContent).where(MediaContent.numeric_id == numeric_id))
    return result.scalars().first()


async def get_media_content_by_custom_code(session: AsyncSession, custom_code: str) -> Optional[MediaContent]:
    """Matnli kod bo'yicha kontent (find)."""
    result = await session.execute(select(MediaContent).where(MediaContent.custom_code == custom_code))
    return result.scalars().first()


async def get_media_content_by_id(session: AsyncSession, content_id: int) -> Optional[MediaContent]:
    """ID bo'yicha kontent (polimorfik, epizodlar bilan). OUT selectinload(ratings/tags) olib tashlangan."""
    poly = with_polymorphic(MediaContent, [Movie, Series, Cartoon])
    stmt = select(poly).where(MediaContent.id == content_id).options(selectinload(poly.episodes))
    result = await session.execute(stmt)
    return result.scalars().first()


async def search_media_content_by_title(
    session: AsyncSession,
    query: str,
    *,
    content_type: Optional[MediaContentType] = None,
    min_rating: Optional[float] = None,
    min_views: Optional[int] = None,
    genre: Optional[str] = None,
    release_year: Optional[int] = None,
    country: Optional[str] = None,
    language: Optional[str] = None,
    sort_by: Optional[str] = None,
    sort_order: str = "desc",
    limit: Optional[int] = None,
    offset: int = 0,
) -> List[MediaContent]:
    """Nom bo'yicha find — **dialect-explicit**: Postgres'da FTS (`to_tsvector`), aks holda `ILIKE`.

    Filtr/sort/pagination bilan. FTS regconfig FIKSIRLANGAN literal (`pg_catalog.english`) — `ix_mediacontent_fts`
    funksional GIN indeksiga AYNAN mos (indeks ishlaydi) va `language` filtridan AJRATILGAN (uzbek kabi qiymatlar
    PG regconfig sifatida mavjud emas → xato bo'lardi). `coalesce(description,'')` — NULL-tavsifli qatorlar ham
    qidiruvga tushadi (indeks bilan bir xil ifoda). Har ikki dialekt title+description bo'yicha qidiradi (izchil).
    """
    like = f"%{query}%"
    bind = session.bind
    use_fts = bind is not None and bind.dialect.name == "postgresql"
    if use_fts:
        # regconfig LITERAL bo'lishi shart (bound param EMAS): immutable indeks ifodasiga mos + text->regconfig
        # resolyatsiya xatosidan qochadi. Faqat qidiruv matni bound param. Ifoda ix_mediacontent_fts bilan aynan bir xil.
        fts_pred = text(
            "to_tsvector('pg_catalog.english', title || ' ' || coalesce(description, '')) "
            "@@ plainto_tsquery('pg_catalog.english', :fts_query)"
        ).bindparams(fts_query=query)
        stmt = select(MediaContent).where(fts_pred)
    else:
        stmt = select(MediaContent).where(
            MediaContent.title.ilike(like) | func.coalesce(MediaContent.description, "").ilike(like)
        )
    stmt = _apply_filters(stmt, content_type, min_rating, min_views, genre, release_year, country, language)
    stmt = _apply_sort(stmt, sort_by, sort_order)
    if limit is not None:
        stmt = stmt.limit(limit)
    stmt = stmt.offset(offset)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_all_media_content(
    session: AsyncSession,
    *,
    content_type: Optional[MediaContentType] = None,
    min_rating: Optional[float] = None,
    min_views: Optional[int] = None,
    genre: Optional[str] = None,
    release_year: Optional[int] = None,
    country: Optional[str] = None,
    language: Optional[str] = None,
    sort_by: Optional[str] = None,
    sort_order: str = "desc",
    limit: Optional[int] = None,
    offset: int = 0,
) -> List[MediaContent]:
    """Barcha kontent — filtr/sort/pagination bilan (browse)."""
    stmt = _apply_filters(
        select(MediaContent), content_type, min_rating, min_views, genre, release_year, country, language
    )
    stmt = _apply_sort(stmt, sort_by, sort_order)
    if limit is not None:
        stmt = stmt.limit(limit)
    stmt = stmt.offset(offset)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_random_media_content(session: AsyncSession) -> Optional[MediaContent]:
    """Tasodifiy kontent (discover) — **dialect-aware** (DB-agnostic; qo'shni `search` bilan bir xil naqsh).

    Postgres: `TABLESAMPLE BERNOULLI` (tez), bo'sh namuna bo'lsa `ORDER BY random()`ga tushadi. Boshqa dialektlar
    to'g'ridan-to'g'ri tasodifiy tartib: SQLite/PG `random()`, MySQL `rand()`. TABLESAMPLE'ni dialekt-guardsiz
    ishlatish SQLite/MySQL'da sintaksis xatosi berardi (fallback hech qachon ishlamasdi).
    """
    bind = session.bind
    dialect = bind.dialect.name if bind is not None else ""
    if dialect == "postgresql":
        stmt = select(MediaContent).from_statement(
            text("SELECT * FROM mediacontent TABLESAMPLE BERNOULLI(0.01) LIMIT 1")
        )
        content = (await session.execute(stmt)).scalars().first()
        if content:
            return content
    rand = func.rand() if dialect == "mysql" else func.random()
    return (await session.execute(select(MediaContent).order_by(rand).limit(1))).scalars().first()


async def count_total_media_content(session: AsyncSession) -> int:
    """Jami kontent soni."""
    return (await session.execute(select(func.count(MediaContent.id)))).scalar_one()


async def increment_views_count(
    session: AsyncSession, content_id: int, increment_by: int = 1
) -> Optional[MediaContent]:
    """Ko'rishlar sonini oshiradi (watch side-effect). Audit chaqiruvi olib tashlangan."""
    stmt = (
        update(MediaContent)
        .where(MediaContent.id == content_id)
        .values(views_count=MediaContent.views_count + increment_by)
        .returning(MediaContent)
    )
    return (await session.execute(stmt)).scalars().first()
