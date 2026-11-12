import { useMemo } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useCatalogSearchInfinite } from '../../../lib/api'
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

/** /search — results for the top-bar query (?q). Poster grid + load-more. */
export default function SearchPage() {
    const [searchParams] = useSearchParams()
    const q = searchParams.get('q') ?? ''

    const query = useCatalogSearchInfinite(q)
    const items = useMemo(
        () => query.data?.pages.flatMap((page) => page.items) ?? [],
        [query.data],
    )

    return (
        <div className="content" style={{ paddingTop: 24 }}>
            {q.trim() === '' ? (
                <div className="empty-editorial">
                    <div className="empty-editorial__title">Nimani qidiramiz?</div>
                    <p>Yuqoridagi qidiruv orqali film, serial yoki multfilm nomini kiriting.</p>
                </div>
            ) : (
                <>
                    <div className="result-head">
                        <h2>“{q}” bo‘yicha</h2>
                        {!query.isPending && !query.isError && (
                            <div className="result-head__right">
                                <span className="result-head__count">
                                    {items.length}
                                    {query.hasNextPage ? '+' : ''} ta topildi
                                </span>
                            </div>
                        )}
                    </div>

                    {query.isPending ? (
                        <PosterGridSkeleton count={8} />
                    ) : query.isError ? (
                        <StateView
                            emoji="😕"
                            title="Qidiruvda xatolik"
                            message="Birozdan so‘ng qayta urinib ko‘ring."
                            action={
                                <button className="btn btn--ghost" onClick={() => query.refetch()}>
                                    Qayta urinish
                                </button>
                            }
                        />
                    ) : items.length === 0 ? (
                        <div className="empty-editorial">
                            <div className="empty-editorial__title">Hech narsa topilmadi</div>
                            <p>“{q}” bo‘yicha mos kontent yo‘q. Boshqa so‘z bilan qidirib ko‘ring.</p>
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
                </>
            )}
        </div>
    )
}
