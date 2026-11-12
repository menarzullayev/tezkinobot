import { Link } from 'react-router-dom'
import { useRandomCatalog, type CatalogItem } from '../../../lib/api'
import { contentTypeLabel, formatRating, metaLine, splitBilingual, splitDescription } from '../../../lib/format'
import { toggleFavorite, useIsFavorite } from '../../../lib/favorites'
import { toneForSeed } from '../lib/tone'
import { cleanGenre, cleanSynopsis, cleanTitle } from '../lib/titleText'
import CodeStamp, { filmCode } from './CodeStamp'

const PlayGlyph = () => (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
        <path d="M8 5.14v13.72L19 12z" />
    </svg>
)
const PlusGlyph = ({ done }: { done: boolean }) => (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d={done ? 'M20 6 9 17l-5-5' : 'M12 5v14M5 12h14'} />
    </svg>
)

function HeroBody({ item }: { item: CatalogItem }) {
    const fav = useIsFavorite(item.id)
    const hasRating = item.rating !== null && !Number.isNaN(item.rating)
    const meta = metaLine([item.release_year, contentTypeLabel(item.content_type), cleanGenre(item.genre)])
    // The raw description carries the ingest's "Asl nom:" SEO line and a Russian half glued
    // onto the Uzbek one. The hero shows two lines of the Uzbek synopsis and nothing else.
    const lede = splitBilingual(cleanSynopsis(splitDescription(item.description).synopsis)).uz

    return (
        <div className="hero__body">
            <span className="hero__eyebrow">Haftaning tavsiyasi</span>
            <h1 className="hero__title">{cleanTitle(item.title)}</h1>
            <div className="hero__meta">
                {meta && <span>{meta}</span>}
                {hasRating && <span className="rate">★ {formatRating(item.rating)}</span>}
            </div>
            {lede && <p className="hero__lede">{lede}</p>}
            <div className="hero__actions">
                <Link to={`/title/${item.id}`} className="btn btn--primary">
                    <PlayGlyph />
                    Tomosha
                </Link>
                <button
                    type="button"
                    className={`btn btn--ghost${fav ? ' is-active' : ''}`}
                    aria-pressed={fav}
                    onClick={() => toggleFavorite(item)}
                >
                    <PlusGlyph done={fav} />
                    {fav ? "Ro'yxatda" : "Ro'yxatga"}
                </button>
                <CodeStamp code={filmCode(item)} />
            </div>
        </div>
    )
}

/**
 * The featured hero: one poster filling the full width, fading into the canvas.
 *
 * The poster is the thesis — before any label, the first thing on screen is artwork at
 * the largest size the page will ever show it. It is a 2:3 image stretched to a 16:9-ish
 * band, so a light blur absorbs the upscale and turns it into atmosphere rather than a
 * soft-focus mistake; the bottom fades to canvas so the title sits on ink, not on picture.
 * The pick comes from /catalog/random and is stable for the session, so it never flickers.
 */
export default function Hero() {
    const { data, isPending } = useRandomCatalog()

    return (
        <section className="hero" aria-label="Tavsiya etilgan film">
            <div className="hero__media" style={{ background: toneForSeed(data?.id ?? 0) }}>
                {data?.poster_url && <img className="hero__img" src={data.poster_url} alt="" aria-hidden="true" />}
                <div className="hero__fade" />
            </div>

            {data ? (
                <HeroBody item={data} />
            ) : (
                <div className="hero__body">
                    <span className="hero__eyebrow">Haftaning tavsiyasi</span>
                    {isPending ? (
                        <div className="skeleton hero__title-skel" aria-hidden="true" />
                    ) : (
                        <>
                            <h1 className="hero__title">Tezkino</h1>
                            <p className="hero__lede">
                                O'zbek tilida tarjima kinolar, seriallar va multfilmlar.
                            </p>
                        </>
                    )}
                </div>
            )}
        </section>
    )
}
