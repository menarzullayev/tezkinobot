"""core media find/watch query'lari (ADR-003 / boundary-map).

Legacy `media_queries`'dan find/watch READ yo'llari — **audit-decoupled**: `handle_query_exception`/
`add_audit_log_transactional`/audit importlari OLIB TASHLANGAN, xatolar bare `raise` bilan chiqadi
(yangi exception taksonomiyasi shart emas). aiogram/fastapi yo'q. Admin CRUD (add/update/
delete) — OUT, bu yerda yo'q.
"""

from datetime import date
from typing import Any

from sqlalchemy import Select, case, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload, with_polymorphic
from sqlalchemy.sql.elements import ColumnElement

from core.db.models.enums import MediaContentType
from core.db.models.media import Cartoon, MediaContent, Movie, Series


def _escape_like(value: str) -> str:
    r"""LIKE metabelgilarini ekranlash — foydalanuvchi kiritmasi `%`/`_` wildcard bo'lib ishlamasin (\, %, _)."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _apply_filters[R](
    stmt: Select[R],
    content_type: MediaContentType | None,
    min_rating: float | None,
    min_views: int | None,
    genre: str | None,
    release_year: int | None,
    country: str | None,
    language: str | None,
    include_unpublished: bool = False,
) -> Select[R]:
    # Fail-safe: default FAQAT nashr etilgan kontent (domen qoidasi — nashr etilmagan draft'lar ommaga chiqmasin).
    # Admin yo'llari `include_unpublished=True` bilan opt-out qiladi.
    if not include_unpublished:
        stmt = stmt.where(MediaContent.is_published.is_(True))
    if content_type:
        stmt = stmt.where(MediaContent.content_type == content_type)
    if min_rating is not None:
        stmt = stmt.where(MediaContent.rating >= min_rating)
    if min_views is not None:
        stmt = stmt.where(MediaContent.views_count >= min_views)
    if genre:
        stmt = stmt.where(MediaContent.genre.ilike(f"%{_escape_like(genre)}%", escape="\\"))
    if release_year is not None:
        stmt = stmt.where(MediaContent.release_year == release_year)
    if country:
        stmt = stmt.where(MediaContent.country.ilike(f"%{_escape_like(country)}%", escape="\\"))
    if language:
        stmt = stmt.where(MediaContent.language == language)
    return stmt


def _implausible_year_flag() -> ColumnElement[int]:
    """Imkonsiz kelajak yili bo'lgan yozuvlarni belgilaydi (0 = normal, 1 = shubhali).

    Katalog yili crawler'da sarlavha/URL'dan regex bilan chiqariladi va ba'zan film nomidagi
    yoki URL'dagi post ID'ni yil deb oladi (masalan "2067: Davr tuynugi" → 2067, `/2094-...` → 2094).
    Bu yozuvlar `release_year DESC` tartibida hamma haqiqiy kontentdan yuqoriga chiqib, bosh
    sahifadagi birinchi rail'ni egallab oladi. Bu yerda ular yashirilmaydi — faqat oxirga suriladi.
    """
    return case((MediaContent.release_year > date.today().year + 1, 1), else_=0)


def _apply_sort[R](stmt: Select[R], sort_by: str | None, sort_order: str) -> Select[R]:
    col: Any
    if sort_by == "rating":
        col = MediaContent.rating
    elif sort_by == "views_count":
        col = MediaContent.views_count
    elif sort_by == "release_year":
        col = MediaContent.release_year
    else:
        col = MediaContent.created_at
    # nulls_last: unrated (NULL rating) / undated (NULL release_year) kontent hech qachon "top" bo'lib chiqmasin —
    # Postgres DESC default'i NULLS FIRST edi (audit finding E). views_count/created_at NOT NULL → ular uchun no-op.
    ordering = col.desc() if sort_order == "desc" else col.asc()
    # Barqaror ikkilamchi tartib (id): teng qiymatlar (masalan views_count=0 yoki bir xil yil) sahifalar aro
    # deterministik bo'lsin — aks holda infinite-scroll dublikat/o'tkazib yuborishga olib keladi.
    if sort_by == "release_year":
        # Shubhali yillar birinchi navbatda pastga — qolgan tartib o'zgarmaydi.
        return stmt.order_by(
            _implausible_year_flag().asc(), ordering.nulls_last(), MediaContent.id.desc()
        )
    return stmt.order_by(ordering.nulls_last(), MediaContent.id.desc())


def _published_guard[R](stmt: Select[R], include_unpublished: bool) -> Select[R]:
    """Fail-safe: default faqat nashr etilgan kontent (admin `include_unpublished=True` bilan opt-out)."""
    return stmt if include_unpublished else stmt.where(MediaContent.is_published.is_(True))


async def get_media_content_by_numeric_id(
    session: AsyncSession, numeric_id: int, *, include_unpublished: bool = False
) -> MediaContent | None:
    """Raqamli kod bo'yicha kontent (find — numeric-code seam). Default nashr etilgan."""
    stmt = _published_guard(
        select(MediaContent).where(MediaContent.numeric_id == numeric_id), include_unpublished
    )
    return (await session.execute(stmt)).scalars().first()


async def get_media_content_by_custom_code(
    session: AsyncSession, custom_code: str, *, include_unpublished: bool = False
) -> MediaContent | None:
    """Matnli kod bo'yicha kontent (find). Default nashr etilgan."""
    stmt = _published_guard(
        select(MediaContent).where(MediaContent.custom_code == custom_code), include_unpublished
    )
    return (await session.execute(stmt)).scalars().first()


async def increment_views_by_custom_code(session: AsyncSession, custom_code: str) -> None:
    """`views_count`'ni +1 qiladi (watch-intent / ticket signal → real ommaviylik). Caller commits.

    Atomik `views_count = views_count + 1` (read-modify-write emas) — bir vaqtdagi tomoshalar aro poyga yo'q."""
    from sqlalchemy import update

    await session.execute(
        update(MediaContent)
        .where(MediaContent.custom_code == custom_code)
        .values(views_count=MediaContent.views_count + 1)
    )


async def get_media_content_by_id(
    session: AsyncSession, content_id: int, *, include_unpublished: bool = False
) -> MediaContent | None:
    """ID bo'yicha kontent (polimorfik, epizodlar bilan). Default nashr etilgan."""
    poly = with_polymorphic(MediaContent, [Movie, Series, Cartoon])
    stmt = _published_guard(
        select(poly).where(MediaContent.id == content_id).options(selectinload(poly.episodes)),
        include_unpublished,
    )
    return (await session.execute(stmt)).scalars().first()


async def search_media_content_by_title(
    session: AsyncSession,
    query: str,
    *,
    content_type: MediaContentType | None = None,
    min_rating: float | None = None,
    min_views: int | None = None,
    genre: str | None = None,
    release_year: int | None = None,
    country: str | None = None,
    language: str | None = None,
    sort_by: str | None = None,
    sort_order: str = "desc",
    limit: int | None = None,
    offset: int = 0,
    include_unpublished: bool = False,
) -> list[MediaContent]:
    """Nom bo'yicha find — **case-insensitive substring** (`ILIKE '%q%'`) barcha dialektlarda (ADR-007).

    `title` YOKI `coalesce(description,'')` bo'yicha substring — dev (SQLite) va prod (Postgres) **izchil** natija
    beradi (avvalgi FTS whole-word/stemmed edi → divergent). LIKE metabelgilar ekranlangan (wildcard-abuse yo'q).
    Default faqat nashr etilgan (`include_unpublished=False`). Katta katalog perf: opt-in `pg_trgm` (ADR-007; YAGNI).

    Relevance: `title` mos kelgan qatorlar FAQAT `description` bo'yicha mos kelganlardan OLDIN keladi (dialekt-xavfsiz
    `CASE WHEN title ILIKE %q% THEN 0 ELSE 1` — SQLite/Postgres bir xil). Keyin joriy `sort_by/sort_order`, oxirida
    `id` — determik (bir xil relevance/sort qiymatlarida tartib barqaror). Browse bilan bir xil filtrlarni qo'llaydi.
    """
    like = f"%{_escape_like(query)}%"
    title_match = MediaContent.title.ilike(like, escape="\\")
    stmt = select(MediaContent).where(
        title_match | func.coalesce(MediaContent.description, "").ilike(like, escape="\\")
    )
    stmt = _apply_filters(
        stmt,
        content_type,
        min_rating,
        min_views,
        genre,
        release_year,
        country,
        language,
        include_unpublished,
    )
    # Relevance PRIMARY: title-substring (rank 0) description-only (rank 1) dan oldin — created_at DESC ustidan
    # hukmron (audit gap: title mosligi prioritetsiz edi). CASE — standart SQL, SQLite+Postgres bir xil rendered.
    stmt = stmt.order_by(case((title_match, 0), else_=1))
    stmt = _apply_sort(stmt, sort_by, sort_order)
    stmt = stmt.order_by(MediaContent.id)  # barqaror yakuniy tiebreaker (dialektlar aro determik)
    if limit is not None:
        stmt = stmt.limit(limit)
    stmt = stmt.offset(offset)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_all_media_content(
    session: AsyncSession,
    *,
    content_type: MediaContentType | None = None,
    min_rating: float | None = None,
    min_views: int | None = None,
    genre: str | None = None,
    release_year: int | None = None,
    country: str | None = None,
    language: str | None = None,
    sort_by: str | None = None,
    sort_order: str = "desc",
    limit: int | None = None,
    offset: int = 0,
    include_unpublished: bool = False,
) -> list[MediaContent]:
    """Barcha kontent — filtr/sort/pagination bilan (browse). Default faqat nashr etilgan."""
    stmt = _apply_filters(
        select(MediaContent),
        content_type,
        min_rating,
        min_views,
        genre,
        release_year,
        country,
        language,
        include_unpublished,
    )
    stmt = _apply_sort(stmt, sort_by, sort_order)
    if limit is not None:
        stmt = stmt.limit(limit)
    stmt = stmt.offset(offset)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_random_media_content(
    session: AsyncSession, *, include_unpublished: bool = False
) -> MediaContent | None:
    """Tasodifiy kontent (discover) — **dialect-aware** (DB-agnostic; qo'shni `search` bilan bir xil naqsh).

    Avval POSTER'li nashr etilgan filmni afzal ko'radi (discover hero'da doim backdrop bo'lsin); postersiz bazada
    eski dialect-aware yo'lga tushadi — Postgres: `TABLESAMPLE BERNOULLI` (tez), bo'sh namuna bo'lsa `ORDER BY
    random()`; SQLite/PG `random()`, MySQL `rand()`. Default faqat nashr etilgan.
    `pub_sql` — statik literal (foydalanuvchi kiritmasi emas), injection yo'q.
    """
    bind = session.bind
    dialect = bind.dialect.name if bind is not None else ""
    rand = func.rand() if dialect == "mysql" else func.random()

    # Prefer a published film WITH a poster so the discover hero always has a backdrop image.
    poster_stmt = (
        _published_guard(select(MediaContent), include_unpublished)
        .where(MediaContent.poster_url.is_not(None))
        .order_by(rand)
        .limit(1)
    )
    content: MediaContent | None = (await session.execute(poster_stmt)).scalars().first()
    if content:
        return content

    # Fallback (no posters yet): dialect-aware any-random pick.
    pub_sql = "" if include_unpublished else " WHERE is_published = true"
    if dialect == "postgresql":
        stmt = select(MediaContent).from_statement(
            text(f"SELECT * FROM mediacontent TABLESAMPLE BERNOULLI(0.01){pub_sql} LIMIT 1")  # noqa: S608
        )
        pg_row: MediaContent | None = (await session.execute(stmt)).scalars().first()
        if pg_row:
            return pg_row
    stmt2 = _published_guard(select(MediaContent), include_unpublished).order_by(rand).limit(1)
    return (await session.execute(stmt2)).scalars().first()


async def count_total_media_content(session: AsyncSession) -> int:
    """Jami kontent soni."""
    return (await session.execute(select(func.count(MediaContent.id)))).scalar_one()


async def increment_views_count(
    session: AsyncSession, content_id: int, increment_by: int = 1
) -> MediaContent | None:
    """Ko'rishlar sonini oshiradi (watch side-effect). Audit chaqiruvi olib tashlangan."""
    stmt = (
        update(MediaContent)
        .where(MediaContent.id == content_id)
        .values(views_count=MediaContent.views_count + increment_by)
        .returning(MediaContent)
    )
    return (await session.execute(stmt)).scalars().first()
