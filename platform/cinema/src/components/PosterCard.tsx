import { Link } from 'react-router-dom'
import type { CatalogItem } from '../lib/api'
import { contentTypeLabel, formatRating } from '../lib/format'
import { qualityBadge, toneForSeed } from '../lib/tone'
import { toggleFavorite, useIsFavorite } from '../lib/favorites'

interface PosterCardProps {
    item: CatalogItem
    /** Optional episode/label line shown above the title (e.g. "3-fasl"). */
    ep?: string
    /** Optional 0–100 watch progress bar. */
    progress?: number
}

const HeartFilled = () => (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="var(--accent, #c96442)" stroke="var(--accent, #c96442)" strokeWidth="1.5" aria-hidden="true">
        <path d="M12 21s-7-4.5-9.5-9C1 9 2.5 5.3 6 5.3c2 0 3.2 1.3 4 2.4.8-1.1 2-2.4 4-2.4 3.5 0 5 3.7 3.5 6.7C19 16.5 12 21 12 21z" />
    </svg>
)

const HeartOutline = () => (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#faf9f5" strokeWidth="1.8" aria-hidden="true">
        <path d="M12 21s-7-4.5-9.5-9C1 9 2.5 5.3 6 5.3c2 0 3.2 1.3 4 2.4.8-1.1 2-2.4 4-2.4 3.5 0 5 3.7 3.5 6.7C19 16.5 12 21 12 21z" />
    </svg>
)

/**
 * The catalog poster from the handoff (Poster.dc.html): 2:3 frame, quality badge,
 * fav heart, hover play, Newsreader title, genre·year·★rating, optional progress.
 *
 * The frame is a real <Link> (open-in-new-tab works); the fav <button> is a sibling
 * so we never nest interactive controls. The gradient "tone" is the background until
 * the catalog ships `poster_url`, at which point the real image is used with the tone
 * as a fallback layer beneath it.
 */
export default function PosterCard({ item, ep, progress }: PosterCardProps) {
    const fav = useIsFavorite(item.id)
    const genre = item.genre ?? contentTypeLabel(item.content_type)
    const hasRating = item.rating !== null && !Number.isNaN(item.rating)
    const tone = toneForSeed(item.id)
    const posterUrl = item.poster_url ?? null
    // "Yangi" = a current-year release (premiere). Cheap, honest recency cue on the card.
    const isNew = item.release_year === new Date().getFullYear()

    return (
        <div className="pcard">
            <Link to={`/title/${item.id}`} className="pcard__frame" aria-label={item.title}>
                <div className="pcard__tone" style={{ background: tone }} aria-hidden="true" />
                {posterUrl && <img className="pcard__img" src={posterUrl} alt="" loading="lazy" decoding="async" />}
                <div className="pcard__sheen" aria-hidden="true" />
                <div className="pcard__shade" aria-hidden="true" />
                <span className="pcard__badge">{qualityBadge(item.file_type)}</span>
                {isNew && <span className="pcard__new">Yangi</span>}
                <div className="pcard__play" aria-hidden="true">
                    <span>
                        <svg width="17" height="17" viewBox="0 0 24 24" fill="currentColor">
                            <path d="M8 5.14v13.72L19 12z" />
                        </svg>
                    </span>
                </div>
                <div className="pcard__caption">
                    {ep && <div className="pcard__ep">{ep}</div>}
                    <div className="pcard__title">{item.title}</div>
                    <div className="pcard__meta">
                        <span>{genre}</span>
                        {item.release_year != null && (
                            <>
                                <span className="dot-sep">·</span>
                                <span>{item.release_year}</span>
                            </>
                        )}
                        {hasRating && (
                            <>
                                <span className="dot-sep">·</span>
                                <span className="pcard__rate">★ {formatRating(item.rating)}</span>
                            </>
                        )}
                    </div>
                </div>
                {typeof progress === 'number' && progress > 0 && (
                    <div className="pcard__progress" aria-hidden="true">
                        <i style={{ width: `${Math.min(100, progress)}%` }} />
                    </div>
                )}
            </Link>
            <button
                type="button"
                className="pcard__fav"
                aria-label={fav ? 'Sevimlilardan olib tashlash' : 'Sevimlilarga qo‘shish'}
                aria-pressed={fav}
                onClick={(e) => {
                    e.preventDefault()
                    e.stopPropagation()
                    toggleFavorite(item)
                }}
            >
                {fav ? <HeartFilled /> : <HeartOutline />}
            </button>
        </div>
    )
}
