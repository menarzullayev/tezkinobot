import type { CatalogDetail } from '../../../lib/api'
import { useCatalogBrowseInfinite } from '../../../lib/api'
import PosterCard from './PosterCard'

interface SimilarRailProps {
    data: CatalogDetail
}

/**
 * "O'xshash kinolar" — a rail of same-type, same-genre titles, sorted by rating. Uses the
 * first browse page, drops the current title, and renders nothing when there is no genre
 * to match on or nothing left to show (no blank shelf).
 */
export default function SimilarRail({ data }: SimilarRailProps) {
    const query = useCatalogBrowseInfinite({
        content_type: data.content_type,
        genre: data.genre ?? undefined,
        sort_by: 'rating',
        sort_order: 'desc',
    })

    const items = (query.data?.pages[0]?.items ?? []).filter((item) => item.id !== data.id)
    if (query.isPending || query.isError || items.length === 0) return null

    return (
        <section className="tsection">
            <div className="tsection__head">
                <h2 className="tsection__title">O‘xshash kinolar</h2>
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
