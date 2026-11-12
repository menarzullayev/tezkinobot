import { useMemo } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useCatalogBrowseInfinite } from '../../../lib/api'
import type { CatalogSortBy } from '../../../lib/api'
import { contentTypeLabel } from '../../../lib/format'
import { hasActiveFilter, readBrowseFilters, toggleHref } from '../../../lib/browseParams'
import Hero from '../components/Hero'
import YearChips from '../components/YearChips'
import GenreGrid from '../components/GenreGrid'
import ContentRail from '../components/ContentRail'
import ForYouRail from '../components/ForYouRail'
import PosterCard from '../components/PosterCard'
import { StateView } from '../components/StateViews'

function PosterGridSkeleton({ count = 12 }: { count?: number }) {
    return (
        <div className="poster-grid" aria-hidden="true">
            {Array.from({ length: count }).map((_, i) => (
                <div key={i} className="skeleton skeleton--poster" />
            ))}
        </div>
    )
}

/** The sort dimensions the browse grid offers (label → api sort_by). */
const SORT_OPTIONS: Array<{ value: CatalogSortBy; label: string }> = [
    { value: 'release_year', label: 'Yangi' },
    { value: 'views_count', label: 'Mashhur' },
    { value: 'rating', label: 'Reyting' },
]

/** A small chip row that toggles the `sort` browse param (preserving other filters). */
function SortChips() {
    const [sp] = useSearchParams()
    const { sort } = readBrowseFilters(sp)
    return (
        <div className="sort-chips" role="group" aria-label="Saralash">
            {SORT_OPTIONS.map((o) => (
                <Link
                    key={o.value}
                    to={toggleHref(sp, 'sort', o.value)}
                    className={`chip${sort === o.value ? ' is-active' : ''}`}
                    aria-current={sort === o.value ? 'true' : undefined}
                >
                    {o.label}
                </Link>
            ))}
        </div>
    )
}

/** Filtered browse: real paginated grid for the active type/genre/year/sort filters. */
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

    const items = useMemo(
        () => query.data?.pages.flatMap((page) => page.items) ?? [],
        [query.data],
    )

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
        <section className="filtered">
            <div className="result-head">
                <h2>{label}</h2>
                <div className="result-head__right">
                    {!query.isPending && !query.isError && (
                        <span className="result-head__count">
                            {items.length}
                            {query.hasNextPage ? '+' : ''} ta
                        </span>
                    )}
                    <Link className="chip" to="/">
                        Tozalash ✕
                    </Link>
                </div>
            </div>

            <SortChips />

            {query.isPending ? (
                <PosterGridSkeleton />
            ) : query.isError ? (
                <StateView
                    emoji="😕"
                    title="Katalogni yuklab bo‘lmadi"
                    message="Ulanishda xatolik yuz berdi. Birozdan so‘ng qayta urinib ko‘ring."
                    action={
                        <button className="btn btn--ghost" onClick={() => query.refetch()}>
                            Qayta urinish
                        </button>
                    }
                />
            ) : items.length === 0 ? (
                <div className="empty-editorial">
                    <div className="empty-editorial__title">Hech narsa topilmadi</div>
                    <p>Boshqa nom, yil yoki janr bo‘yicha qidirib ko‘ring.</p>
                    <Link to="/" className="empty-editorial__btn">
                        Barcha filmlar
                    </Link>
                </div>
            ) : (
                <>
                    <div className="poster-grid">
                        {items.map((item) => (
                            <PosterCard key={item.id} item={item} />
                        ))}
                    </div>
                    {query.hasNextPage && (
                        <div className="pager">
                            <button
                                type="button"
                                className="page-btn"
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

/** Home: featured hero, year + genre browse controls, and content rails or a filtered grid. */
export default function BrowsePage() {
    const [sp] = useSearchParams()
    const filtered = hasActiveFilter(readBrowseFilters(sp))

    return (
        <div className="content">
            {!filtered && (
                <>
                    <Link to="/live" className="live-cta">
                        <span className="live-cta__pill">LIVE</span>
                        <span className="live-cta__title">ZO'R TV — jonli efir</span>
                        <span className="live-cta__go">Tomosha →</span>
                    </Link>
                    <Hero />
                </>
            )}
            <YearChips />
            <GenreGrid />

            {filtered ? (
                <FilteredResults />
            ) : (
                <>
                    {/* "Siz uchun" self-hides for anonymous / cold-start viewers (no signal). Markers are
                        decorative serif numbers; when 01 is absent the list simply starts visibly at 02. */}
                    <ForYouRail marker="01" />
                    <ContentRail title="Yangi filmlar" marker="02" sortBy="release_year" />
                    <ContentRail title="Top / mashhur" marker="03" sortBy="views_count" />
                    <ContentRail contentType="movie" title="Kinolar" marker="04" />
                    <ContentRail contentType="series" title="Seriallar" marker="05" />
                    <ContentRail contentType="cartoon" title="Multfilmlar" marker="06" />
                    <ContentRail title="Treylerlar" marker="07" genre="Treyler" allHref="/?genre=Treyler" />
                    <ContentRail title="Xorij kinolar" marker="08" language="russian" allHref="/?lang=russian" />
                    <ContentRail title="Inglizcha" marker="09" language="english" allHref="/?lang=english" />
                </>
            )}
        </div>
    )
}
