import { Link } from 'react-router-dom'
import { useCatalogBrowseInfinite, type CatalogContentType } from '../lib/api'
import PosterCard from './PosterCard'

interface ContentRailProps {
    contentType: CatalogContentType
    title: string
    /** Small serif marker before the title (e.g. "01"). */
    marker: string
}

/**
 * A horizontal rail of one content type. Uses the real browse endpoint and shows
 * the first page; the section renders nothing while empty so the home never shows a
 * blank rail. "Barchasi" jumps to the filtered grid for that type.
 */
export default function ContentRail({ contentType, title, marker }: ContentRailProps) {
    const query = useCatalogBrowseInfinite({ content_type: contentType, sort_by: 'created_at', sort_order: 'desc' })
    const items = query.data?.pages[0]?.items ?? []

    // Loading — a light rail of skeleton posters so the home doesn't jump.
    if (query.isPending) {
        return (
            <section className="rail-block">
                <div className="shead">
                    <div className="shead__left">
                        <span className="shead__marker">{marker}</span>
                        <h2>{title}</h2>
                    </div>
                </div>
                <div className="rail">
                    {Array.from({ length: 6 }).map((_, i) => (
                        <div key={i} className="skeleton rail__skel" />
                    ))}
                </div>
            </section>
        )
    }

    // Error or empty — omit the rail entirely (tasteful, no blank shelf).
    if (query.isError || items.length === 0) return null

    return (
        <section className="rail-block">
            <div className="shead">
                <div className="shead__left">
                    <span className="shead__marker">{marker}</span>
                    <h2>{title}</h2>
                </div>
                <Link to={`/?type=${contentType}`} className="shead__all">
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
