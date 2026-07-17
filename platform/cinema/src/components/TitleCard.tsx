import { Link } from 'react-router-dom'
import type { CatalogItem } from '../lib/api'
import { metaLine } from '../lib/format'
import PosterPlaceholder from './PosterPlaceholder'
import Rating from './Rating'

/** A single catalog title in a grid: poster + title + year·genre·rating. */
export default function TitleCard({ item }: { item: CatalogItem }) {
    const meta = metaLine([item.release_year, item.genre])

    return (
        <Link to={`/title/${item.id}`} className="card" aria-label={item.title}>
            <div className="card__poster">
                <PosterPlaceholder
                    title={item.title}
                    seed={item.id}
                    contentType={item.content_type}
                />
            </div>
            <div className="card__title">{item.title}</div>
            <div className="card__meta">
                {meta && <span>{meta}</span>}
                {meta && item.rating !== null && <span className="dot">·</span>}
                <Rating value={item.rating} />
            </div>
        </Link>
    )
}
