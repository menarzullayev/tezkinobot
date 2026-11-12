import { Link } from 'react-router-dom'
import { useCatalogBrowseInfinite } from '../../../lib/api'
import { useFavorites } from '../../../lib/favorites'
import { seenIds, topGenre } from '../../../lib/recommendations'
import { useResumeList } from '../../../lib/resume'
import PosterCard from './PosterCard'

/**
 * "Siz uchun" — a personalized rail (ADR-015, V1). Ranks the viewer's most-watched/favorited genre and shows
 * the top-rated titles in it, excluding what they've already seen. Purely client-side over the local resume +
 * favorite stores; renders nothing for anonymous / cold-start viewers (no signal) so the "Top / mashhur" rail
 * covers popularity instead — no blank shelf, no popularity shown under a personalized title.
 *
 * The rail title stays neutral ("Siz uchun"), not "because you watched X" — an over-the-shoulder privacy choice
 * (security lens). No stream handles are exposed: this rides the same public catalog browse endpoint as every
 * other rail.
 */
export default function ForYouRail({ marker }: { marker: string }) {
    // Reactive: re-ranks when the stores update (e.g. after the authed server merge pulls in more history).
    const resume = useResumeList()
    const favorites = useFavorites()

    const genre = topGenre([...resume, ...favorites])
    const excluded = seenIds(resume, favorites)

    // No personalization signal → render nothing (rail-03 popularity covers this viewer). The hook call stays
    // unconditional (rules-of-hooks); `enabled: !!genre` skips the actual fetch for anonymous/cold-start viewers
    // (the majority), so we don't fire a discarded catalog request on every home render.
    const query = useCatalogBrowseInfinite(
        { genre: genre ?? undefined, sort_by: 'rating', sort_order: 'desc' },
        { enabled: !!genre },
    )

    if (!genre) return null

    const items = (query.data?.pages[0]?.items ?? []).filter((item) => !excluded.has(item.id))
    if (query.isPending || query.isError || items.length === 0) return null

    return (
        <section className="rail-block">
            <div className="shead">
                <div className="shead__left">
                    <span className="shead__marker">{marker}</span>
                    <h2>Siz uchun</h2>
                </div>
                <Link to={`/?genre=${encodeURIComponent(genre)}`} className="shead__all">
                    Barchasi
                </Link>
            </div>
            <div className="rail">
                {items.map((item) => (
                    <div key={item.id} className="rail__item">
                        <PosterCard item={item} />
                    </div>
                ))}
            </div>
        </section>
    )
}
