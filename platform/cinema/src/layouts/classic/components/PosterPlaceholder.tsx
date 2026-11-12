import type { CatalogContentType } from '../../../lib/api'
import { contentTypeLabel, hueFromString, posterInitial } from '../../../lib/format'

interface PosterPlaceholderProps {
    title: string
    seed: string | number
    contentType?: CatalogContentType
    showBadge?: boolean
}

/**
 * Tasteful placeholder poster. There is no real thumbnail URL in the public
 * catalog (thumbnail_file_id is an opaque Telegram id we never fetch), so we
 * render a warm two-tone gradient keyed off the title + a big serif initial.
 */
export default function PosterPlaceholder({
    title,
    seed,
    contentType,
    showBadge = true,
}: PosterPlaceholderProps) {
    const hue = hueFromString(String(seed) + title)
    // Keep the palette warm and muted so it sits inside the parchment system.
    const from = `hsl(${hue}, 32%, 46%)`
    const to = `hsl(${(hue + 34) % 360}, 38%, 32%)`

    return (
        <div
            className="poster"
            style={{ background: `linear-gradient(150deg, ${from}, ${to})` }}
            aria-hidden="true"
        >
            {showBadge && contentType && (
                <span className="poster__badge">{contentTypeLabel(contentType)}</span>
            )}
            <span className="poster__initial">{posterInitial(title)}</span>
        </div>
    )
}
