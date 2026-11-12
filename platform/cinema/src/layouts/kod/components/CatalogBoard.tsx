import { useMemo, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useCatalogBrowseInfinite, type CatalogSortBy } from '../../../lib/api'
import { hasActiveFilter, readBrowseFilters, toggleHref } from '../../../lib/browseParams'
import { CONTENT_TYPES, GENRES, YEARS } from '../lib/taxonomy'
import { BoardSkeleton } from './StateViews'
import TicketRow from './TicketRow'

const SORTS: Array<{ value: CatalogSortBy; label: string }> = [
    { value: 'created_at', label: 'Yangi qo‘shilgan' },
    { value: 'release_year', label: 'Yil' },
    { value: 'views_count', label: 'Mashhur' },
    { value: 'rating', label: 'Reyting' },
]

/** The `/?…` href with one filter key removed — the "Barchasi" reset for a single row. */
function clearHref(sp: URLSearchParams, key: string): string {
    const next = new URLSearchParams(sp)
    next.delete(key)
    const qs = next.toString()
    return qs ? `/?${qs}` : '/'
}

/**
 * One labelled switch row on the control panel. The gutter label is the board's own vocabulary
 * (Tur / Saralash / Janr / Yil) — a departure board names its columns, it does not leave them bare.
 */
function FilterRow({ label, children }: { label: string; children: ReactNode }) {
    return (
        <div className="frow">
            <span className="frow__label">{label}</span>
            <div className="frow__track">{children}</div>
        </div>
    )
}

/**
 * The catalog, deliberately secondary.
 *
 * Concept B's page belongs to the command bar; this is what is on the board underneath it while
 * you decide. Rows, not a poster grid — every entry leads with its code. Filters live in the URL
 * (`browseParams`), so a filtered board is shareable and the back button behaves.
 */
export default function CatalogBoard() {
    const [sp] = useSearchParams()
    const filters = readBrowseFilters(sp)
    const filtered = hasActiveFilter(filters)
    const sort = filters.sort ?? 'created_at'

    const query = useCatalogBrowseInfinite({
        content_type: filters.contentType ?? undefined,
        genre: filters.genre ?? undefined,
        release_year: filters.year ?? undefined,
        sort_by: sort,
        sort_order: 'desc',
    })

    const items = useMemo(() => query.data?.pages.flatMap((p) => p.items) ?? [], [query.data])

    return (
        <section className="board" aria-label="Katalog">
            <div className="board__head">
                <h2 className="board__title">Katalog</h2>
                <span className="board__count">
                    {query.isPending || query.isError
                        ? '—'
                        : `${items.length}${query.hasNextPage ? '+' : ''} ta yozuv`}
                </span>
            </div>

            <div className="board__panel">
                <FilterRow label="Tur">
                    <Link to={clearHref(sp, 'type')} className={`fchip${!filters.contentType ? ' is-on' : ''}`}>
                        Barchasi
                    </Link>
                    {CONTENT_TYPES.map(({ type, label }) => (
                        <Link
                            key={type}
                            to={toggleHref(sp, 'type', type)}
                            className={`fchip${filters.contentType === type ? ' is-on' : ''}`}
                            aria-current={filters.contentType === type ? 'true' : undefined}
                        >
                            {label}
                        </Link>
                    ))}
                </FilterRow>

                <FilterRow label="Saralash">
                    {SORTS.map((s) => (
                        <Link
                            key={s.value}
                            to={toggleHref(sp, 'sort', s.value)}
                            className={`fchip${sort === s.value ? ' is-on' : ''}`}
                            aria-current={sort === s.value ? 'true' : undefined}
                        >
                            {s.label}
                        </Link>
                    ))}
                </FilterRow>

                <FilterRow label="Janr">
                    {GENRES.map((g) => (
                        <Link
                            key={g}
                            to={toggleHref(sp, 'genre', g)}
                            className={`fchip${filters.genre === g ? ' is-on' : ''}`}
                            aria-current={filters.genre === g ? 'true' : undefined}
                        >
                            {g}
                        </Link>
                    ))}
                </FilterRow>

                <FilterRow label="Yil">
                    {YEARS.map((y) => (
                        <Link
                            key={y}
                            to={toggleHref(sp, 'year', String(y))}
                            className={`fchip${filters.year === y ? ' is-on' : ''}`}
                            aria-current={filters.year === y ? 'true' : undefined}
                        >
                            {y}
                        </Link>
                    ))}
                </FilterRow>

                {filtered && (
                    <div className="board__reset">
                        <Link to="/" className="fchip fchip--reset">
                            Filtrni tozalash ✕
                        </Link>
                    </div>
                )}
            </div>

            {query.isPending ? (
                <BoardSkeleton />
            ) : query.isError ? (
                <div className="state">
                    <p className="state__title">Katalogni yuklab bo‘lmadi</p>
                    <p className="state__text">Ulanishda xatolik. Birozdan so‘ng qayta urinib ko‘ring.</p>
                    <button type="button" className="btn btn--ghost" onClick={() => query.refetch()}>
                        Qayta urinish
                    </button>
                </div>
            ) : items.length === 0 ? (
                <div className="state">
                    <p className="state__title">Bu filtrda yozuv yo‘q</p>
                    <p className="state__text">Boshqa janr, yil yoki turni tanlang.</p>
                    <Link to="/" className="btn btn--ghost">
                        Filtrni tozalash
                    </Link>
                </div>
            ) : (
                <>
                    <div className="board__rows">
                        {items.map((item) => (
                            <TicketRow key={item.id} item={item} />
                        ))}
                    </div>
                    {query.hasNextPage && (
                        <div className="pager">
                            <button
                                type="button"
                                className="btn btn--ghost"
                                disabled={query.isFetchingNextPage}
                                onClick={() => query.fetchNextPage()}
                            >
                                {query.isFetchingNextPage ? 'Yuklanmoqda…' : 'Yana yuklash'}
                            </button>
                        </div>
                    )}
                </>
            )}
        </section>
    )
}
