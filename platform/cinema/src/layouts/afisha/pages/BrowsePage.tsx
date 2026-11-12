import { useMemo } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useCatalogBrowseInfinite, type CatalogSortBy } from '../../../lib/api'
import { contentTypeLabel } from '../../../lib/format'
import { hasActiveFilter, readBrowseFilters, toggleHref } from '../../../lib/browseParams'
import Hero from '../components/Hero'
import ContentRail from '../components/ContentRail'
import ForYouRail from '../components/ForYouRail'
import PosterCard from '../components/PosterCard'
import { PosterGridSkeleton, StateView } from '../components/StateViews'

/** The sort dimensions the browse grid offers (label → api sort_by). */
const SORT_OPTIONS: Array<{ value: CatalogSortBy; label: string }> = [
    { value: 'release_year', label: 'Yangi' },
    { value: 'views_count', label: 'Mashhur' },
    { value: 'rating', label: 'Reyting' },
]

/** Filtered browse: the real paginated grid for the active type/genre/year/sort filters. */
function FilteredResults() {
    const [sp] = useSearchParams()
    const filters = readBrowseFilters(sp)

    const query = useCatalogBrowseInfinite({
        content_type: filters.contentType ?? undefined,
        genre: filters.genre ?? undefined,
        release_year: filters.year ?? undefined,
        language: filters.language ?? undefined,
        sort_by: filters.sort ?? 'created_at',
        sort_order: 'desc',
    })

    const items = useMemo(() => query.data?.pages.flatMap((page) => page.items) ?? [], [query.data])

    const langLabel =
        filters.language === 'russian'
            ? 'Xorij / Ruscha'
            : filters.language === 'english'
              ? 'Inglizcha'
              : filters.language === 'uzbek'
                ? "O'zbekcha"
                : null

    const label =
        [
            filters.genre,
            langLabel,
            filters.year ? String(filters.year) : null,
            filters.contentType ? contentTypeLabel(filters.contentType) : null,
        ]
            .filter(Boolean)
            .join(' · ') || 'Filmlar'

    return (
        <section className="results">
            <div className="results__head">
                <h1 className="results__title">{label}</h1>
                <div className="results__right">
                    {!query.isPending && !query.isError && (
                        <span className="results__count">
                            {items.length}
                            {query.hasNextPage ? '+' : ''} ta
                        </span>
                    )}
                    <Link className="chip" to="/">
                        Tozalash
                    </Link>
                </div>
            </div>

            <div className="sortrow" role="group" aria-label="Saralash">
                {SORT_OPTIONS.map((o) => (
                    <Link
                        key={o.value}
                        to={toggleHref(sp, 'sort', o.value)}
                        className={`chip${filters.sort === o.value ? ' is-active' : ''}`}
                        aria-current={filters.sort === o.value ? 'true' : undefined}
                    >
                        {o.label}
                    </Link>
                ))}
            </div>

            {query.isPending ? (
                <PosterGridSkeleton count={18} />
            ) : query.isError ? (
                <StateView
                    emoji="😕"
                    title="Katalog yuklanmadi"
                    message="Ulanishda xatolik. Birozdan so'ng qayta urinib ko'ring."
                    action={
                        <button type="button" className="btn btn--ghost" onClick={() => query.refetch()}>
                            Qayta urinish
                        </button>
                    }
                />
            ) : items.length === 0 ? (
                <StateView
                    emoji="🔍"
                    title="Hech narsa topilmadi"
                    message="Boshqa janr, yil yoki tur bo'yicha qidirib ko'ring."
                    action={
                        <Link to="/" className="btn btn--ghost">
                            Barcha filmlar
                        </Link>
                    }
                />
            ) : (
                <>
                    <div className="pgrid">
                        {items.map((item) => (
                            <PosterCard key={item.id} item={item} />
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

/**
 * Home — a poster hall.
 *
 * One full-bleed featured poster, then rails running off the edge of the screen. No
 * sidebar, no genre wall, no year chips: filtering lives in the sheet behind the top
 * bar's "Filtr" control, and everything the viewer sees here is artwork. Apply a filter
 * and the hall becomes a grid.
 */
export default function BrowsePage() {
    const [sp] = useSearchParams()
    const filtered = hasActiveFilter(readBrowseFilters(sp))

    if (filtered) {
        return (
            <div className="browse">
                <FilteredResults />
            </div>
        )
    }

    return (
        <div className="browse">
            <Hero />
            <ForYouRail />
            <ContentRail title="Yangi filmlar" sortBy="release_year" />
            <ContentRail title="Top / mashhur" sortBy="views_count" />
            <ContentRail title="Kinolar" contentType="movie" />
            <ContentRail title="Seriallar" contentType="series" />
            <ContentRail title="Multfilmlar" contentType="cartoon" />
            <ContentRail title="Treylerlar" genre="Treyler" allHref="/?genre=Treyler" />
            <ContentRail title="Xorij kinolar" language="russian" allHref="/?lang=russian" />
            <ContentRail title="Inglizcha" language="english" allHref="/?lang=english" />
        </div>
    )
}
