import { Link } from 'react-router-dom'
import type { CatalogItem } from '../../../lib/api'
import { toneForSeed } from '../lib/tone'
import { toggleFavorite, useIsFavorite } from '../../../lib/favorites'
import { cleanTitle } from '../lib/titleText'
import CodeStamp, { filmCode } from './CodeStamp'

interface PosterCardProps {
    item: CatalogItem
    /** Optional 0–100 watch progress bar (Continue list). */
    progress?: number
}

const Heart = ({ filled }: { filled: boolean }) => (
    <svg
        width="15"
        height="15"
        viewBox="0 0 24 24"
        fill={filled ? 'currentColor' : 'none'}
        stroke="currentColor"
        strokeWidth="1.8"
        aria-hidden="true"
    >
        <path d="M12 21s-7-4.5-9.5-9C1 9 2.5 5.3 6 5.3c2 0 3.2 1.3 4 2.4.8-1.1 2-2.4 4-2.4 3.5 0 5 3.7 3.5 6.7C19 16.5 12 21 12 21z" />
    </svg>
)

/**
 * The catalog card: a borderless 2:3 poster, the film code stamped in its bottom-left
 * corner, and title + year underneath. Nothing else.
 *
 * Everything the old card carried on the artwork — quality badge, genre, rating, a
 * "Yangi" flag, a hover play glyph — was chrome competing with the poster. The poster
 * IS the information; a viewer scanning a wall of them reads pictures, not labels. The
 * two things a picture cannot say (what it is called, and the code you quote to the bot)
 * are the two things that stay.
 *
 * The frame is a real <Link> so open-in-new-tab works; the favourite <button> is a
 * sibling, never nested inside it.
 */
export default function PosterCard({ item, progress }: PosterCardProps) {
    const fav = useIsFavorite(item.id)
    const posterUrl = item.poster_url ?? null
    // The ingest bakes SEO tails into some titles; a poster wall shows the name only.
    const title = cleanTitle(item.title)

    return (
        <div className="pcard">
            <Link to={`/title/${item.id}`} className="pcard__frame" style={{ background: toneForSeed(item.id) }}>
                {posterUrl ? (
                    <img className="pcard__img" src={posterUrl} alt={title} loading="lazy" decoding="async" />
                ) : (
                    // No artwork: a neutral grey plate carrying the title. Never an invented colour.
                    <span className="pcard__fallback">{title}</span>
                )}
                <span className="pcard__shade" aria-hidden="true" />
                <CodeStamp code={filmCode(item)} className="pcard__stamp" />
                {typeof progress === 'number' && progress > 0 && (
                    <span className="pcard__progress" aria-hidden="true">
                        <i style={{ width: `${Math.min(100, progress)}%` }} />
                    </span>
                )}
            </Link>

            <button
                type="button"
                className="pcard__fav"
                aria-label={fav ? 'Sevimlilardan olib tashlash' : "Sevimlilarga qo'shish"}
                aria-pressed={fav}
                onClick={() => toggleFavorite(item)}
            >
                <Heart filled={fav} />
            </button>

            <div className="pcard__caption">
                <div className="pcard__title">{title}</div>
                {item.release_year != null && <div className="pcard__year">{item.release_year}</div>}
            </div>
        </div>
    )
}
