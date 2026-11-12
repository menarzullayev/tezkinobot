import { useState } from 'react'
import { Link } from 'react-router-dom'
import type { CatalogItem } from '../../../lib/api'
import { contentTypeLabel, formatRating } from '../../../lib/format'
import { cleanTitle, filmCode, hasRating } from '../lib/dossier'
import { toneForSeed } from '../lib/tone'
import { toggleFavorite, useIsFavorite } from '../../../lib/favorites'

interface PosterCardProps {
    item: CatalogItem
    /** Optional 0–100 watch progress bar. */
    progress?: number
}

const BookmarkIcon = ({ filled }: { filled: boolean }) => (
    <svg width="13" height="13" viewBox="0 0 24 24" fill={filled ? 'currentColor' : 'none'} stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M6 4h12v16l-6-4-6 4z" />
    </svg>
)

/**
 * One entry in the archive.
 *
 * A card you read, not just scan: poster, title, a compact meta line, and the
 * accession number in tabular mono. Because every code sits in the same place
 * at the same width, the codes align into a legible column down the whole grid
 * — the register running beneath the wall of posters.
 *
 * The frame is a real <Link> (open-in-new-tab works); the bookmark <button> is
 * a sibling so interactive controls are never nested.
 */
export default function PosterCard({ item, progress }: PosterCardProps) {
    const fav = useIsFavorite(item.id)
    // Posters are hotlinked from the source site; when one 404s or the host is
    // unreachable we fall back to the same neutral block a posterless row gets,
    // rather than leaving an empty frame.
    const [imgBroken, setImgBroken] = useState(false)
    const rated = hasRating(item.rating)
    const posterUrl = imgBroken ? null : item.poster_url ?? null
    const code = filmCode(item)
    const title = cleanTitle(item.title)
    // Only the two episodic types earn a corner tag; "kino" is the default and
    // labelling it would just be noise at this density.
    const typeTag = item.content_type === 'movie' ? null : contentTypeLabel(item.content_type)

    return (
        <article className="card">
            <Link to={`/title/${item.id}`} className="card__link">
                <div className="card__frame" style={posterUrl ? undefined : { background: toneForSeed(item.id) }}>
                    {posterUrl ? (
                        <img
                            className="card__img"
                            src={posterUrl}
                            alt=""
                            loading="lazy"
                            decoding="async"
                            onError={() => setImgBroken(true)}
                        />
                    ) : (
                        <span className="card__blank">{title}</span>
                    )}
                    {typeTag && <span className="card__type">{typeTag}</span>}
                    {typeof progress === 'number' && progress > 0 && (
                        <div className="card__progress" aria-hidden="true">
                            <i style={{ width: `${Math.min(100, progress)}%` }} />
                        </div>
                    )}
                </div>
                <div className="card__body">
                    <h3 className="card__title">{title}</h3>
                    <div className="card__meta">
                        <span>{item.release_year ?? '—'}</span>
                        {rated && (
                            <>
                                <span className="card__sep" aria-hidden="true">
                                    ·
                                </span>
                                <span>★ {formatRating(item.rating)}</span>
                            </>
                        )}
                    </div>
                    <div className="card__code">{code}</div>
                </div>
            </Link>
            <button
                type="button"
                className="card__fav"
                aria-label={fav ? `${title} — sevimlilardan olib tashlash` : `${title} — sevimlilarga qo'shish`}
                aria-pressed={fav}
                onClick={(e) => {
                    e.preventDefault()
                    e.stopPropagation()
                    toggleFavorite(item)
                }}
            >
                <BookmarkIcon filled={fav} />
            </button>
        </article>
    )
}
