import type { CatalogDetail } from '../../../lib/api'
import { useCatalogBrowseInfinite } from '../../../lib/api'
import PosterCard from './PosterCard'
import { SectionHead } from './DetailView'

interface SimilarStripProps {
    data: CatalogDetail
}

/**
 * "Shu javonda" — the neighbouring shelf: same type, same genre, best rated
 * first. Rendered as the same dense grid the browse page uses, not a rail:
 * Concept C has no carousels anywhere. Renders nothing when the shelf is empty.
 */
export default function SimilarStrip({ data }: SimilarStripProps) {
    const query = useCatalogBrowseInfinite({
        content_type: data.content_type,
        genre: data.genre ?? undefined,
        sort_by: 'rating',
        sort_order: 'desc',
    })

    const items = (query.data?.pages[0]?.items ?? []).filter((item) => item.id !== data.id).slice(0, 12)
    if (query.isPending || query.isError || items.length === 0) return null

    return (
        <section className="sec">
            <SectionHead title="Shu javonda" />
            <div className="grid" style={{ padding: 0 }}>
                {items.map((item) => (
                    <PosterCard key={item.id} item={item} />
                ))}
            </div>
        </section>
    )
}
