import { Link } from 'react-router-dom'
import type { CatalogItem } from '../../../lib/api'
import { codeHref, filmCode, groupCode } from '../lib/code'
import { formatRating } from '../../../lib/format'
import { displayGenre } from '../lib/taxonomy'
import { qualityBadge } from '../lib/tone'
import { toggleFavorite, useIsFavorite } from '../../../lib/favorites'

interface TicketRowProps {
    item: CatalogItem
    /** Compact variant used inside the command bar's result list (no fav control, tighter). */
    compact?: boolean
    /** Optional 0–100 watch progress (Davom ettirish). Rendered as a stub fill + a text percent. */
    progress?: number
    /** Called on activation — lets the command bar close itself when a result is opened. */
    onOpen?: () => void
    /** Wired by the command bar's listbox: `id` + `role="option"` + active styling. */
    optionId?: string
    active?: boolean
}

const HeartIcon = ({ filled }: { filled: boolean }) => (
    <svg
        width="15"
        height="15"
        viewBox="0 0 24 24"
        fill={filled ? 'currentColor' : 'none'}
        stroke="currentColor"
        strokeWidth="1.9"
        aria-hidden="true"
    >
        <path d="M12 21s-7-4.5-9.5-9C1 9 2.5 5.3 6 5.3c2 0 3.2 1.3 4 2.4.8-1.1 2-2.4 4-2.4 3.5 0 5 3.7 3.5 6.7C19 16.5 12 21 12 21z" />
    </svg>
)

/**
 * The catalog card of Concept B — a torn ticket stub, not a poster tile.
 *
 * The weighting is deliberately inverted from a streaming grid: the CODE is the largest, loudest
 * thing on the row (mono, amber, tabular) because the code is what the viewer arrived holding.
 * The poster is a small subordinate plate. A perforation rule separates the stub from the body,
 * and that perforation is the concept's recurring form — it repeats on the title ticket.
 *
 * The row is one <Link> so open-in-new-tab works; the favourite <button> is a sibling, never a
 * nested control. Posterless titles get a neutral plate carrying the code — never a coloured
 * placeholder.
 */
export default function TicketRow({
    item,
    compact = false,
    progress,
    onOpen,
    optionId,
    active = false,
}: TicketRowProps) {
    const fav = useIsFavorite(item.id)
    const code = filmCode(item)
    // A 0.0 score is missing data wearing a number — printing "★ 0.0" reads as "rated terrible".
    const hasRating = item.rating !== null && !Number.isNaN(item.rating) && item.rating > 0
    const genre = displayGenre(item.genre)
    const pct = typeof progress === 'number' && progress > 0 ? Math.min(100, Math.round(progress)) : null

    return (
        <article
            className={`trow${compact ? ' trow--compact' : ''}${active ? ' is-active' : ''}`}
            role={optionId ? 'option' : undefined}
            id={optionId}
            aria-selected={optionId ? active : undefined}
        >
            <Link to={codeHref(item)} className="trow__hit" onClick={onOpen} tabIndex={optionId ? -1 : undefined}>
                <span className="trow__stub">
                    <span className="trow__kod">Kod</span>
                    <span className="trow__code">{groupCode(code)}</span>
                </span>

                <span className="trow__perf" aria-hidden="true" />

                <span className="trow__plate">
                    {item.poster_url ? (
                        <img className="trow__img" src={item.poster_url} alt="" loading="lazy" decoding="async" />
                    ) : (
                        <span className="trow__blank" aria-hidden="true">
                            {String(code).slice(-2)}
                        </span>
                    )}
                </span>

                <span className="trow__body">
                    <span className="trow__title">{item.title}</span>
                    <span className="trow__meta">
                        {item.release_year != null && <span className="trow__cell">{item.release_year}</span>}
                        {genre && <span className="trow__cell">{genre}</span>}
                        {item.country && <span className="trow__cell trow__cell--wide">{item.country}</span>}
                        {pct != null && <span className="trow__cell trow__cell--on">{pct}% ko‘rilgan</span>}
                    </span>
                </span>

                <span className="trow__right">
                    <span className="trow__q">{qualityBadge(item.file_type)}</span>
                    {hasRating && (
                        <span className="trow__rate">
                            <span className="vh">Reyting </span>
                            <span aria-hidden="true">★</span> {formatRating(item.rating)}
                        </span>
                    )}
                </span>
            </Link>

            {!compact && (
                <button
                    type="button"
                    className={`trow__fav${fav ? ' is-on' : ''}`}
                    aria-label={fav ? 'Sevimlilardan olib tashlash' : 'Sevimlilarga qo‘shish'}
                    aria-pressed={fav}
                    onClick={() => toggleFavorite(item)}
                >
                    <HeartIcon filled={fav} />
                </button>
            )}

            {pct != null && (
                <span className="trow__progress" aria-hidden="true">
                    <i style={{ width: `${pct}%` }} />
                </span>
            )}
        </article>
    )
}
