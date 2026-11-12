import { useMemo } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useCatalogSearchInfinite } from '../../../lib/api'
import TicketRow from '../components/TicketRow'
import { BoardSkeleton, StateView } from '../components/StateViews'

/**
 * /search — the full result list for a text query.
 *
 * The command bar answers on the spot for the first handful; this is where the rest of them live,
 * for a query worth paging through.
 */
export default function SearchPage() {
    const [sp] = useSearchParams()
    const q = sp.get('q') ?? ''
    const query = useCatalogSearchInfinite(q)
    const items = useMemo(() => query.data?.pages.flatMap((p) => p.items) ?? [], [query.data])

    return (
        <div className="col">
            <section className="board">
                <div className="board__head">
                    <h1 className="board__title">{q.trim() ? `“${q}” bo‘yicha` : 'Qidiruv'}</h1>
                    {!query.isPending && !query.isError && q.trim() !== '' && (
                        <span className="board__count">
                            {items.length}
                            {query.hasNextPage ? '+' : ''} ta topildi
                        </span>
                    )}
                </div>

                {q.trim() === '' ? (
                    <StateView
                        title="Nimani qidiramiz?"
                        message="Bosh sahifadagi buyruq qatoriga film nomini yoki kodini kiriting."
                        action={
                            <Link to="/" className="btn btn--primary">
                                Kod kiritish
                            </Link>
                        }
                    />
                ) : query.isPending ? (
                    <BoardSkeleton count={5} />
                ) : query.isError ? (
                    <StateView
                        title="Qidiruvda xatolik"
                        message="Birozdan so‘ng qayta urinib ko‘ring."
                        action={
                            <button type="button" className="btn btn--ghost" onClick={() => query.refetch()}>
                                Qayta urinish
                            </button>
                        }
                    />
                ) : items.length === 0 ? (
                    <StateView
                        title="Natija topilmadi"
                        message={`“${q}” bo‘yicha mos kontent yo‘q. Boshqa so‘z bilan qidirib ko‘ring.`}
                        action={
                            <Link to="/" className="btn btn--ghost">
                                Katalogga qaytish
                            </Link>
                        }
                    />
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
        </div>
    )
}
