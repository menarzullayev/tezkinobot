import type { CatalogContentType } from '../lib/api'
import { contentTypeLabel } from '../lib/format'

const TYPES: CatalogContentType[] = ['movie', 'series', 'cartoon']

interface FilterChipsProps {
    value: CatalogContentType | null
    onChange: (value: CatalogContentType | null) => void
}

/** content_type filter chips: Hammasi / Kino / Serial / Multfilm. */
export default function FilterChips({ value, onChange }: FilterChipsProps) {
    return (
        <div className="chips" role="group" aria-label="Turi bo'yicha filtr">
            <button
                type="button"
                className={`chip${value === null ? ' chip--active' : ''}`}
                aria-pressed={value === null}
                onClick={() => onChange(null)}
            >
                Hammasi
            </button>
            {TYPES.map((type) => (
                <button
                    key={type}
                    type="button"
                    className={`chip${value === type ? ' chip--active' : ''}`}
                    aria-pressed={value === type}
                    onClick={() => onChange(type)}
                >
                    {contentTypeLabel(type)}
                </button>
            ))}
        </div>
    )
}
