import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useSearchParams } from 'react-router-dom'
import { useCatalogBrowseInfinite } from '../../../lib/api'
import { applyLanguage, readArchiveFilters } from '../lib/archiveFilters'
import FilterRail from '../components/FilterRail'
import ResultsBar from '../components/ResultsBar'
import ArchiveGrid, { GridSkeleton } from '../components/ArchiveGrid'
import { StateView } from '../components/StateViews'

/**
 * The audio-track cut runs client-side (the catalog API has no language param),
 * so a sparse choice would otherwise show two cards and look stuck. When the cut
 * is active we keep pulling pages until the grid has something to show, bounded
 * so a genuinely empty cut still terminates.
 */
const REFINE_TARGET = 24
const REFINE_MAX_PAGES = 12

/** Remember where the reader was, per cut, so returning from a title lands them back. */
const SCROLL_KEY = 'tezkino.archive.scroll'

function readScroll(): Record<string, number> {
    try {
        return JSON.parse(sessionStorage.getItem(SCROLL_KEY) ?? '{}') as Record<string, number>
    } catch {
        return {}
    }
}

/**
 * Browse — the archive itself.
 *
 * No hero and no rails: a persistent filter rail beside a dense grid of the
 * whole catalogue. Every cut lives in the URL, so the view is shareable and a
 * reload restores it exactly.
 */
export default function BrowsePage() {
    const [sp] = useSearchParams()
    const location = useLocation()
    const filters = readArchiveFilters(sp)
    const [railOpen, setRailOpen] = useState(false)

    const query = useCatalogBrowseInfinite({
        content_type: filters.contentType ?? undefined,
        genre: filters.genre ?? undefined,
        release_year: filters.year ?? undefined,
        min_rating: filters.rating ?? undefined,
        sort_by: filters.sort ?? 'created_at',
        sort_order: 'desc',
    })

    const loaded = useMemo(() => query.data?.pages.flatMap((page) => page.items) ?? [], [query.data])
    const items = useMemo(() => applyLanguage(loaded, filters.lang), [loaded, filters.lang])

    const { fetchNextPage, hasNextPage, isFetchingNextPage } = query
    const loadMore = useCallback(() => {
        if (hasNextPage && !isFetchingNextPage) void fetchNextPage()
    }, [hasNextPage, isFetchingNextPage, fetchNextPage])

    // Keep pulling while a client-side cut has thinned the page out.
    const pageCount = query.data?.pages.length ?? 0
    useEffect(() => {
        if (!filters.lang) return
        if (items.length >= REFINE_TARGET || pageCount >= REFINE_MAX_PAGES) return
        loadMore()
    }, [filters.lang, items.length, pageCount, loadMore])

    // Scroll memory, keyed by the cut. Saved continuously, restored once the
    // cached pages have painted so the grid is tall enough to scroll into.
    const cutKey = location.search || '/'
    const restored = useRef(false)
    useLayoutEffect(() => {
        if (restored.current || items.length === 0) return
        restored.current = true
        const y = readScroll()[cutKey]
        if (y) window.scrollTo(0, y)
    }, [cutKey, items.length])

    useEffect(() => {
        const save = () => {
            try {
                sessionStorage.setItem(SCROLL_KEY, JSON.stringify({ ...readScroll(), [cutKey]: window.scrollY }))
            } catch {
                /* storage disabled — scroll memory is a nicety */
            }
        }
        window.addEventListener('scroll', save, { passive: true })
        return () => {
            save()
            window.removeEventListener('scroll', save)
        }
    }, [cutKey])

    return (
        <div className="archive">
            {/* The page's own heading, ahead of the rail so the document starts at
                h1: the visible chrome here is the counter and the cut, not a title. */}
            <h1 className="sr-only">Katalog</h1>
            <FilterRail open={railOpen} onClose={() => setRailOpen(false)} />

            <main className="results" id="natijalar">
                <ResultsBar
                    count={items.length}
                    hasMore={Boolean(query.hasNextPage)}
                    onOpenFilters={() => setRailOpen(true)}
                />

                {query.isPending ? (
                    <GridSkeleton />
                ) : query.isError ? (
                    <StateView
                        mark="xatolik"
                        title="Katalogni yuklab bo'lmadi"
                        text="Ulanishda muammo bo'ldi. Qayta urinib ko'ring."
                        action={
                            <button type="button" className="btn" onClick={() => query.refetch()}>
                                Qayta urinish
                            </button>
                        }
                    />
                ) : items.length === 0 ? (
                    <StateView
                        mark="bo'sh kesim"
                        title="Bu kesimda hech narsa yo'q"
                        text="Filtrlardan birini olib tashlang yoki boshqa yilni tanlang."
                    />
                ) : (
                    <ArchiveGrid
                        items={items}
                        hasMore={Boolean(query.hasNextPage)}
                        loadingMore={query.isFetchingNextPage}
                        onMore={loadMore}
                    />
                )}
            </main>
        </div>
    )
}
