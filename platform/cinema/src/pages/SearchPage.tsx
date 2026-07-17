import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useCatalogSearchInfinite, type CatalogContentType } from '../lib/api'
import TitleCard from '../components/TitleCard'
import SearchBar from '../components/SearchBar'
import FilterChips from '../components/FilterChips'
import { GridSkeleton, StateView } from '../components/StateViews'

export default function SearchPage() {
    const [searchParams, setSearchParams] = useSearchParams()
    const q = searchParams.get('q') ?? ''
    const [contentType, setContentType] = useState<CatalogContentType | null>(null)

    const query = useCatalogSearchInfinite(q, {
        content_type: contentType ?? undefined,
    })

    const items = useMemo(
        () => query.data?.pages.flatMap((page) => page.items) ?? [],
        [query.data],
    )
    const total = items.length

    const submit = (next: string) => {
        setSearchParams(next ? { q: next } : {})
    }

    return (
        <div className="container" style={{ paddingTop: 32 }}>
            <div className="hero__search" style={{ marginBottom: 26 }}>
                <SearchBar initialValue={q} onSubmit={submit} />
            </div>

            {q.trim() === '' ? (
                <StateView
                    emoji="🔎"
                    title="Nimani qidiramiz?"
                    message="Film, serial yoki multfilm nomini kiriting."
                />
            ) : (
                <>
                    <div className="section-head">
                        <h2>“{q}” bo'yicha natijalar</h2>
                        {!query.isPending && !query.isError && (
                            <span className="section-head__count">
                                {total}
                                {query.hasNextPage ? '+' : ''} ta topildi
                            </span>
                        )}
                    </div>

                    <div className="toolbar" style={{ paddingTop: 0 }}>
                        <FilterChips value={contentType} onChange={setContentType} />
                    </div>

                    {query.isPending ? (
                        <GridSkeleton count={8} />
                    ) : query.isError ? (
                        <StateView
                            emoji="😕"
                            title="Qidiruvda xatolik"
                            message="Birozdan so'ng qayta urinib ko'ring."
                            action={
                                <button className="btn btn--ghost" onClick={() => query.refetch()}>
                                    Qayta urinish
                                </button>
                            }
                        />
                    ) : items.length === 0 ? (
                        <StateView
                            emoji="🫥"
                            title="Hech narsa topilmadi"
                            message={`“${q}” bo'yicha mos kontent yo'q. Boshqa so'z bilan qidirib ko'ring.`}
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
                </>
            )}
        </div>
    )
}
