import { Link } from 'react-router-dom'
import { useCatalogBrowseInfinite, type CatalogContentType, type CatalogSortBy } from '../../../lib/api'
import PosterCard from './PosterCard'

interface ContentRailProps {
    title: string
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
 * A horizontal rail that runs to the viewport edge.
 *
 * Nothing constrains it to a centred column and nothing pads its right side: the row is
 * deliberately cut off by the screen, because a catalog of 13,597 titles should look
 * deeper than the eight posters that happen to fit. The heading is a small uppercase
 * label, not a headline — the posters are the content, the label is a filing tab.
 *
 * Renders nothing while empty so the home never shows a blank shelf.
 */
export default function ContentRail({
    title,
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
                <div className="rail-head">
                    <h2 className="eyebrow">{title}</h2>
                </div>
                <div className="rail">
                    {Array.from({ length: 8 }).map((_, i) => (
                        <div key={i} className="skeleton rail__skel" />
                    ))}
                </div>
            </section>
        )
    }

    if (query.isError || items.length === 0) return null

    return (
        <section className="rail-block">
            <div className="rail-head">
                <h2 className="eyebrow">{title}</h2>
                <Link to={href} className="rail-head__all">
                    Barchasi →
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
