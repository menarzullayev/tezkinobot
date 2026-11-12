import type { CatalogDetail } from '../../../lib/api'
import { useCatalogBrowseInfinite } from '../../../lib/api'
import TicketRow from './TicketRow'

/** Rows shown — the same-genre shelf is a short list, not a second catalog. */
const LIMIT = 5

/**
 * "Shu janrda yana" — same type, same genre, sorted by rating. Drops the current title and renders
 * nothing when there is no genre to match on or nothing left to show, so the screen never ends on
 * an empty shelf.
 */
export default function SimilarBoard({ data }: { data: CatalogDetail }) {
    const query = useCatalogBrowseInfinite({
        content_type: data.content_type,
        genre: data.genre ?? undefined,
        sort_by: 'rating',
        sort_order: 'desc',
    })

    const items = (query.data?.pages[0]?.items ?? []).filter((i) => i.id !== data.id).slice(0, LIMIT)
    if (query.isPending || query.isError || items.length === 0) return null

    return (
        <section className="sect">
            <div className="sect__head">
                <h2 className="sect__title">Shu janrda yana</h2>
            </div>
            <div className="board__rows">
                {items.map((item) => (
                    <TicketRow key={item.id} item={item} />
                ))}
            </div>
        </section>
    )
}
