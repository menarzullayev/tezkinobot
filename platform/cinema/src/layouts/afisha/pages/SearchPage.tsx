import { useMemo } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useCatalogSearchInfinite } from '../../../lib/api'
import PosterCard from '../components/PosterCard'
import { PosterGridSkeleton, StateView } from '../components/StateViews'

/** /search — results for the top-bar query (?q). Poster grid + load-more. */
export default function SearchPage() {
    const [searchParams] = useSearchParams()
    const q = searchParams.get('q') ?? ''

    const query = useCatalogSearchInfinite(q)
    const items = useMemo(() => query.data?.pages.flatMap((page) => page.items) ?? [], [query.data])

    if (q.trim() === '') {
        return (
            <div className="results">
                <StateView emoji="🔍" title="Nimani qidiramiz?" message="Yuqoridagi qidiruvga film nomini kiriting." />
            </div>
        )
    }

    return (
        <div className="results">
            <div className="results__head">
                <h1 className="results__title">{q}</h1>
                {!query.isPending && !query.isError && (
                    <div className="results__right">
                        <span className="results__count">
                            {items.length}
                            {query.hasNextPage ? '+' : ''} ta topildi
                        </span>
                    </div>
                )}
            </div>

            {query.isPending ? (
                <PosterGridSkeleton count={12} />
            ) : query.isError ? (
                <StateView
                    emoji="😕"
                    title="Qidiruvda xatolik"
                    message="Birozdan so'ng qayta urinib ko'ring."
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
                    message="Boshqa so'z bilan qidirib ko'ring."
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
        </div>
    )
}
