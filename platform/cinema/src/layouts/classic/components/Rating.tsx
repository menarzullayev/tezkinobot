import { formatRating } from '../../../lib/format'

/** Inline star + score. Renders nothing when there is no rating. */
export default function Rating({ value }: { value: number | null }) {
    if (value === null || Number.isNaN(value)) return null
    return (
        <span className="rating" title={`Reyting: ${formatRating(value)}`}>
            <span className="rating__star" aria-hidden="true">
                ★
            </span>
            {formatRating(value)}
        </span>
    )
}
