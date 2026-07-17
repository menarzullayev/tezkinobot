import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
    useCatalogBrowseInfinite,
    useRandomCatalog,
    type CatalogContentType,
    type CatalogSortBy,
    type SortOrder,
} from '../lib/api'
import { contentTypeLabel, metaLine } from '../lib/format'
import { useDebouncedValue } from '../lib/useDebouncedValue'
import TitleCard from '../components/TitleCard'
import SearchBar from '../components/SearchBar'
import FilterChips from '../components/FilterChips'
import BrowseFilters, {
    EMPTY_BROWSE_FILTERS,
    type BrowseFilterValues,
} from '../components/BrowseFilters'
import PosterPlaceholder from '../components/PosterPlaceholder'
import Rating from '../components/Rating'
import { GridSkeleton, StateView } from '../components/StateViews'

type SortKey = 'newest' | 'top_rated' | 'most_viewed'

const SORT_OPTIONS: Record<SortKey, { label: string; sort_by: CatalogSortBy; sort_order: SortOrder }> = {
    newest: { label: 'Eng yangi', sort_by: 'created_at', sort_order: 'desc' },
    top_rated: { label: 'Reyting bo‘yicha', sort_by: 'rating', sort_order: 'desc' },
    most_viewed: { label: 'Ko‘p ko‘rilgan', sort_by: 'views_count', sort_order: 'desc' },
}

function FeaturedHero() {
    const { data: featured } = useRandomCatalog()

    return (
        <section className="hero hero--featured">
            <div>
                <div className="hero__eyebrow">O'zbek tilida tarjima kinoteatr</div>
                <h1 className="hero__title">Sevimli kinongizni bir zumda toping</h1>
                <p className="hero__lede">
                    Kinolar, seriallar va multfilmlar — janr, yil va reyting bo'yicha saralang,
                    yoki nomi orqali qidiring.
                </p>
            </div>
            {featured && (
                <Link to={`/title/${featured.id}`} className="hero__featured-card">
                    <div className="hero__featured-poster">
                        <PosterPlaceholder
                            title={featured.title}
                            seed={featured.id}
                            contentType={featured.content_type}
                            showBadge={false}
                        />
                    </div>
                    <div className="hero__featured-body">
                        <div className="hero__featured-label">Tavsiya · {contentTypeLabel(featured.content_type)}</div>
                        <div className="hero__featured-title">{featured.title}</div>
                        <div className="card__meta">
                            {metaLine([featured.release_year, featured.genre]) && (
                                <span>{metaLine([featured.release_year, featured.genre])}</span>
                            )}
                            <Rating value={featured.rating} />
                        </div>
                    </div>
                </Link>
            )}
        </section>
    )
}

export default function BrowsePage() {
    const navigate = useNavigate()
    const [contentType, setContentType] = useState<CatalogContentType | null>(null)
    const [sortKey, setSortKey] = useState<SortKey>('newest')
    const [filters, setFilters] = useState<BrowseFilterValues>(EMPTY_BROWSE_FILTERS)

    // Text fields are debounced so we don't refetch on every keystroke.
    const genre = useDebouncedValue(filters.genre.trim())
    const country = useDebouncedValue(filters.country.trim())
    const yearRaw = useDebouncedValue(filters.year.trim())

    // Only send release_year once it's a full 4-digit year (partial input sends nothing).
    const releaseYear = yearRaw.length === 4 ? Number(yearRaw) : undefined
    const minRating = filters.minRating ? Number(filters.minRating) : undefined

    const sort = SORT_OPTIONS[sortKey]
    const query = useCatalogBrowseInfinite({
        content_type: contentType ?? undefined,
        genre: genre || undefined,
        country: country || undefined,
        release_year: releaseYear,
        min_rating: minRating,
        sort_by: sort.sort_by,
        sort_order: sort.sort_order,
    })

    const items = useMemo(
        () => query.data?.pages.flatMap((page) => page.items) ?? [],
        [query.data],
    )

    const goSearch = (q: string) => {
        if (q) navigate(`/search?q=${encodeURIComponent(q)}`)
    }

    return (
        <div className="container">
            <FeaturedHero />

            <div className="hero__search" style={{ marginBottom: 32 }}>
                <SearchBar onSubmit={goSearch} />
            </div>

            <div className="toolbar">
                <FilterChips value={contentType} onChange={setContentType} />
                <div className="toolbar__spacer" />
                <select
                    className="select"
                    value={sortKey}
                    aria-label="Saralash"
                    onChange={(e) => setSortKey(e.target.value as SortKey)}
                >
                    {(Object.keys(SORT_OPTIONS) as SortKey[]).map((key) => (
                        <option key={key} value={key}>
                            {SORT_OPTIONS[key].label}
                        </option>
                    ))}
                </select>
            </div>

            <BrowseFilters values={filters} onChange={setFilters} />

            {query.isPending ? (
                <GridSkeleton count={12} />
            ) : query.isError ? (
                <StateView
                    emoji="😕"
                    title="Katalogni yuklab bo'lmadi"
                    message="Ulanishda xatolik yuz berdi. Birozdan so'ng qayta urinib ko'ring."
                    action={
                        <button className="btn btn--ghost" onClick={() => query.refetch()}>
                            Qayta urinish
                        </button>
                    }
                />
            ) : items.length === 0 ? (
                <StateView
                    emoji="🎬"
                    title="Katalog hozircha bo'sh"
                    message="Bu bo'limda hali kontent yo'q. Boshqa turini tanlab ko'ring."
                />
            ) : (
                <>
                    <div className="grid">
                        {items.map((item) => (
                            <TitleCard key={item.id} item={item} />
                        ))}
                    </div>
                    {query.hasNextPage && (
                        <div className="load-more">
                            <button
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
        </div>
    )
}
