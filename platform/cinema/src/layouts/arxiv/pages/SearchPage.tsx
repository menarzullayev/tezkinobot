import { useCallback, useMemo } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useCatalogSearchInfinite } from '../../../lib/api'
import ArchiveGrid, { GridSkeleton } from '../components/ArchiveGrid'
import { StateView } from '../components/StateViews'

/** /search — results for the top-bar query (?q), in the same dense grid. */
export default function SearchPage() {
    const [searchParams] = useSearchParams()
    const q = searchParams.get('q') ?? ''

    const query = useCatalogSearchInfinite(q)
    const items = useMemo(() => query.data?.pages.flatMap((page) => page.items) ?? [], [query.data])

    const { fetchNextPage, hasNextPage, isFetchingNextPage } = query
    const loadMore = useCallback(() => {
        if (hasNextPage && !isFetchingNextPage) void fetchNextPage()
    }, [hasNextPage, isFetchingNextPage, fetchNextPage])

    if (q.trim() === '') {
        return (
            <div className="page">
                <StateView
                    mark="qidiruv"
                    title="Nimani qidiramiz?"
                    text="Yuqoridagi maydonga film, serial yoki multfilm nomini yozing."
                />
            </div>
        )
    }

    return (
        <div className="page" id="natijalar">
            <div className="page__head">
                <h1 className="page__title">“{q}” bo‘yicha</h1>
                {!query.isPending && !query.isError && (
                    <span className="page__count">
                        {items.length}
                        {query.hasNextPage ? '+' : ''} ta topildi
                    </span>
                )}
            </div>

            {query.isPending ? (
                <GridSkeleton count={12} />
            ) : query.isError ? (
                <StateView
                    mark="xatolik"
                    title="Qidiruvda xatolik"
                    text="Birozdan so‘ng qayta urinib ko‘ring."
                    action={
                        <button type="button" className="btn" onClick={() => query.refetch()}>
                            Qayta urinish
                        </button>
                    }
                />
            ) : items.length === 0 ? (
                <StateView
                    mark="topilmadi"
                    title="Hech narsa topilmadi"
                    text={`“${q}” bo‘yicha mos yozuv yo‘q. Boshqa so‘z bilan qidirib ko‘ring.`}
                    action={
                        <Link to="/" className="btn btn--primary">
                            Katalogga qaytish
                        </Link>
                    }
                />
            ) : (
                <ArchiveGrid
                    items={items}
                    hasMore={Boolean(query.hasNextPage)}
                    loadingMore={query.isFetchingNextPage}
                    onMore={loadMore}
                />
            )}
        </div>
    )
}
