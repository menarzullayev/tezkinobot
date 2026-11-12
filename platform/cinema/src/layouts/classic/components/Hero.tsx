import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useCatalogBrowseInfinite } from '../../../lib/api'
import { contentTypeLabel, formatRating } from '../../../lib/format'
import { toggleFavorite, useIsFavorite } from '../../../lib/favorites'
import type { CatalogItem } from '../../../lib/api'

/** Karuseldagi slaydlar soni — 9 775 filmli katalog uchun "chuqurlik bor" signali. */
const SLIDE_COUNT = 8
/** Avtomatik almashish oraligi. `prefers-reduced-motion` da umuman ishlamaydi. */
const ROTATE_MS = 7000

function HeroInner({ item }: { item: CatalogItem }) {
    const fav = useIsFavorite(item.id)
    const hasRating = item.rating !== null && !Number.isNaN(item.rating)

    return (
        <div className="hero__body">
            <div className="hero__eyebrow-row">
                <span className="hero__eyebrow">Haftaning tavsiyasi</span>
                <span className="hero__badge">O‘zbek tilida</span>
            </div>
            <h1 className="hero__title">{item.title}</h1>
            {item.description && <p className="hero__lede">{item.description}</p>}
            <div className="hero__meta">
                {item.release_year != null && <span>{item.release_year}</span>}
                {item.release_year != null && <span className="dot-sep">·</span>}
                <span>{contentTypeLabel(item.content_type)}</span>
                {item.genre && (
                    <>
                        <span className="dot-sep">·</span>
                        <span>{item.genre}</span>
                    </>
                )}
                {hasRating && (
                    <>
                        <span className="dot-sep">·</span>
                        <span className="hero__rate">★ {formatRating(item.rating)}</span>
                    </>
                )}
            </div>
            <div className="hero__actions">
                <Link to={`/title/${item.id}`} className="hero__play">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                        <path d="M8 5.14v13.72L19 12z" />
                    </svg>
                    Tomosha qilish
                </Link>
                <button
                    type="button"
                    className={`hero__ghost${fav ? ' is-active' : ''}`}
                    aria-pressed={fav}
                    onClick={() => toggleFavorite(item)}
                >
                    {fav ? (
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                            <path d="M20 6 9 17l-5-5" />
                        </svg>
                    ) : (
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
                            <path d="M12 5v14M5 12h14" />
                        </svg>
                    )}
                    {fav ? 'Ro‘yxatda' : 'Ro‘yxatga'}
                </button>
            </div>
        </div>
    )
}

/**
 * Tavsiya etilgan filmlar karuseli.
 *
 * Ilgari bu bitta tasodifiy tanlov edi — bitta statik hero katalog yupqa degan signal beradi.
 * Endi bir nechta slayd nuqtalar bilan almashadi: katalogda 9 775 film borligi ko'rinadi.
 * Ma'lumotni komponentning o'zi oladi, shuning uchun chaqiruvchi sahifa o'zgarmaydi.
 */
export default function Hero() {
    const { data: pages, isPending } = useCatalogBrowseInfinite({ sort_by: 'views_count', sort_order: 'desc' })
    const slides = (pages?.pages[0]?.items ?? []).filter((it) => it.poster_url).slice(0, SLIDE_COUNT)
    const [index, setIndex] = useState(0)

    // Slaydlar soni o'zgarsa (yuklanib bo'lganda) indeks chegaradan chiqib ketmasin.
    const active = slides.length ? index % slides.length : 0
    const data = slides[active] ?? null

    useEffect(() => {
        if (slides.length < 2) return
        if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
        const timer = window.setInterval(() => setIndex((i) => i + 1), ROTATE_MS)
        return () => window.clearInterval(timer)
    }, [slides.length])

    return (
        // data-glass-context="media" switches every glass control inside the hero to the
        // Clear variant, which dims instead of tinting so labels stay legible over poster art.
        <section
            className={`hero${!data ? ' hero--loading' : ''}`}
            data-glass-context="media"
            aria-label="Tavsiya etilgan filmlar"
            aria-roledescription="karusel"
        >
            {data?.poster_url && (
                <img className="hero__backdrop" src={data.poster_url} alt="" aria-hidden="true" />
            )}
            <div className="hero__scrim" aria-hidden="true" />
            <div className="hero__vignette" aria-hidden="true" />
            {data ? (
                <>
                    <HeroInner item={data} />
                    {slides.length > 1 && (
                        <div className="hero__dots">
                            {slides.map((slide, i) => (
                                <button
                                    key={slide.id}
                                    type="button"
                                    className={`hero__dot${i === active ? ' is-active' : ''}`}
                                    aria-label={`${i + 1}-tavsiya`}
                                    aria-current={i === active}
                                    onClick={() => setIndex(i)}
                                />
                            ))}
                        </div>
                    )}
                </>
            ) : (
                <div className="hero__body">
                    <div className="hero__eyebrow-row">
                        <span className="hero__eyebrow">Haftaning tavsiyasi</span>
                    </div>
                    {isPending ? (
                        <div className="hero__title-skel" aria-hidden="true" />
                    ) : (
                        <>
                            <h1 className="hero__title">Tezkino</h1>
                            <p className="hero__lede">
                                O‘zbek tilida tarjima kinolar, seriallar va multfilmlar — janr, yil va nom
                                bo‘yicha toping.
                            </p>
                        </>
                    )}
                </div>
            )}
        </section>
    )
}
