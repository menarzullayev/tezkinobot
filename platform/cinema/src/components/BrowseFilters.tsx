/** Advanced browse filters: janr, yil, davlat, min. reyting. Controlled, like FilterChips. */

export interface BrowseFilterValues {
    genre: string
    year: string
    country: string
    minRating: string
}

export const EMPTY_BROWSE_FILTERS: BrowseFilterValues = {
    genre: '',
    year: '',
    country: '',
    minRating: '',
}

/** Preset 0–10 rating thresholds — numeric conveniences, not a business taxonomy. */
const RATING_OPTIONS: Array<{ value: string; label: string }> = [
    { value: '', label: 'Barcha reyting' },
    { value: '6', label: '6+ reyting' },
    { value: '7', label: '7+ reyting' },
    { value: '8', label: '8+ reyting' },
    { value: '9', label: '9+ reyting' },
]

interface BrowseFiltersProps {
    values: BrowseFilterValues
    onChange: (values: BrowseFilterValues) => void
}

export function isBrowseFilterActive(values: BrowseFilterValues): boolean {
    return Boolean(values.genre || values.year || values.country || values.minRating)
}

export default function BrowseFilters({ values, onChange }: BrowseFiltersProps) {
    const patch = (part: Partial<BrowseFilterValues>) => onChange({ ...values, ...part })
    const active = isBrowseFilterActive(values)
    const currentYear = new Date().getFullYear()

    return (
        <div className="toolbar toolbar--filters" role="group" aria-label="Qo'shimcha filtrlar">
            <input
                type="text"
                className="filter-input"
                value={values.genre}
                onChange={(e) => patch({ genre: e.target.value })}
                placeholder="Janr"
                aria-label="Janr bo'yicha filtr"
            />
            <input
                type="text"
                className="filter-input"
                inputMode="numeric"
                value={values.year}
                onChange={(e) => patch({ year: e.target.value.replace(/\D/g, '').slice(0, 4) })}
                placeholder="Yil"
                aria-label="Chiqarilgan yil bo'yicha filtr"
                min={1900}
                max={currentYear + 1}
            />
            <input
                type="text"
                className="filter-input"
                value={values.country}
                onChange={(e) => patch({ country: e.target.value })}
                placeholder="Davlat"
                aria-label="Davlat bo'yicha filtr"
            />
            <select
                className="select"
                value={values.minRating}
                aria-label="Minimal reyting bo'yicha filtr"
                onChange={(e) => patch({ minRating: e.target.value })}
            >
                {RATING_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                        {opt.label}
                    </option>
                ))}
            </select>
            {active && (
                <button
                    type="button"
                    className="chip chip--clear"
                    onClick={() => onChange(EMPTY_BROWSE_FILTERS)}
                >
                    Tozalash
                </button>
            )}
        </div>
    )
}
