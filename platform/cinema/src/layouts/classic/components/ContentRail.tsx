import { Link } from 'react-router-dom'
import { useCatalogBrowseInfinite, type CatalogContentType, type CatalogSortBy } from '../../../lib/api'
import PosterCard from './PosterCard'

interface ContentRailProps {
    title: string
    /** Small serif marker before the title (e.g. "01"). */
    marker: string
    /** Optional content-type filter (movie/series/cartoon); omit for a cross-type rail. */
    contentType?: CatalogContentType
    /** Optional genre substring filter (e.g. Treyler, Xorij). */
    genre?: string
    /** Optional exact language filter (uzbek | russian | english). */
    language?: string
    /** Sort dimension for the rail (default recency). "release_year" = new, "views_count" = popular. */
    sortBy?: CatalogSortBy
    /** "Barchasi" target; defaults to the type/genre/lang filter or the sort view. */
    allHref?: string
}

/**
 * A horizontal rail (one content type OR a cross-type sort). Uses the real browse endpoint and shows
 * the first page; renders nothing while empty so the home never shows a blank rail. "Barchasi" jumps to
 * the filtered grid for that dimension.
 */
export default function ContentRail({
    title,
    marker,
    contentType,
    genre,
    language,
    sortBy = 'created_at',
    allHref,
}: ContentRailProps) {
    const query = useCatalogBrowseInfinite({
        content_type: contentType,
        genre,
        language,
        sort_by: sortBy,
        sort_order: 'desc',
    })
    const items = query.data?.pages[0]?.items ?? []
    const href =
        allHref ??
        (genre
            ? `/?genre=${encodeURIComponent(genre)}`
            : language
              ? `/?lang=${encodeURIComponent(language)}`
              : contentType
                ? `/?type=${contentType}`
                : `/?sort=${sortBy}`)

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

    if (query.isError || items.length === 0) return null

    return (
        <section className="rail-block">
            <div className="shead">
                <div className="shead__left">
                    <span className="shead__marker">{marker}</span>
                    <h2>{title}</h2>
                </div>
                <Link to={href} className="shead__all">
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
