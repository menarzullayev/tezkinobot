import { Link } from 'react-router-dom'
import { useCatalogBrowseInfinite } from '../../../lib/api'
import { useFavorites } from '../../../lib/favorites'
import { seenIds, topGenre } from '../../../lib/recommendations'
import { useResumeList } from '../../../lib/resume'
import TicketRow from './TicketRow'

/** Rows shown — a suggestion is a short list, not a shelf. */
const LIMIT = 4

/**
 * "Siz uchun" (ADR-015, V1) — ranks the viewer's most-watched/favourited genre and lists the
 * top-rated titles in it, minus what they have already seen. Purely client-side over the local
 * resume + favourite stores; renders nothing for anonymous / cold-start viewers, so a first-time
 * visitor sees only the command bar and the catalog board.
 *
 * The heading stays neutral ("Siz uchun"), never "because you watched X" — an over-the-shoulder
 * privacy choice carried over unchanged. Same public browse endpoint as everything else.
 */
export default function ForYouBoard() {
    const resume = useResumeList()
    const favorites = useFavorites()

    const genre = topGenre([...resume, ...favorites])
    const excluded = seenIds(resume, favorites)

    // The hook call stays unconditional (rules of hooks); `enabled` skips the request for the
    // majority of viewers, who have no signal at all.
    const query = useCatalogBrowseInfinite(
        { genre: genre ?? undefined, sort_by: 'rating', sort_order: 'desc' },
        { enabled: !!genre },
    )

    if (!genre) return null

    const items = (query.data?.pages[0]?.items ?? []).filter((i) => !excluded.has(i.id)).slice(0, LIMIT)
    if (query.isPending || query.isError || items.length === 0) return null

    return (
        <section className="board board--sub" aria-label="Siz uchun">
            <div className="board__head">
                <h2 className="board__title">Siz uchun</h2>
                <Link className="board__more" to={`/?genre=${encodeURIComponent(genre)}`}>
                    Barchasi
                </Link>
            </div>
            <div className="board__rows">
                {items.map((item) => (
                    <TicketRow key={item.id} item={item} />
                ))}
            </div>
        </section>
    )
}
