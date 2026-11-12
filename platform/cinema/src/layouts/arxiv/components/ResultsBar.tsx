import { Link, useSearchParams } from 'react-router-dom'
import type { CatalogSortBy } from '../../../lib/api'
import { contentTypeLabel } from '../../../lib/format'
import { LANGUAGES } from '../lib/taxonomy'
import { clearCut, readArchiveFilters, toggleCut, type ArchiveKey } from '../lib/archiveFilters'

interface ResultsBarProps {
    /** How many records the current cut has produced so far. */
    count: number
    /** Whether more records exist behind the ones already loaded. */
    hasMore: boolean
    /** Open the filter drawer (mobile only — the rail is static on desktop). */
    onOpenFilters: () => void
}

const SORTS: Array<{ value: CatalogSortBy; label: string }> = [
    { value: 'created_at', label: "Qo'shilgan" },
    { value: 'release_year', label: 'Yil' },
    { value: 'views_count', label: 'Mashhur' },
    { value: 'rating', label: 'Reyting' },
]

const FiltersIcon = () => (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
        <path d="M3 6h18M6 12h12M10 18h4" />
    </svg>
)

/** Group digits so a five-figure holding stays readable: 13597 → "13 597". */
function groupDigits(n: number): string {
    return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ' ')
}

/**
 * The sticky results header.
 *
 * Three things, left to right: how many records the cut has produced, the cut
 * itself written out as dismissable tokens, and the sort control. The counter
 * is the concept's proof — it grows as you page and stops the moment the cut is
 * exhausted, so a well-aimed filter is visibly rewarded with a final number.
 */
export default function ResultsBar({ count, hasMore, onOpenFilters }: ResultsBarProps) {
    const [sp] = useSearchParams()
    const f = readArchiveFilters(sp)
    const sort = f.sort ?? 'created_at'

    const tokens: Array<{ key: ArchiveKey; label: string; value: string }> = []
    if (f.contentType) tokens.push({ key: 'type', label: 'tur', value: contentTypeLabel(f.contentType) })
    if (f.genre) tokens.push({ key: 'genre', label: 'janr', value: f.genre })
    if (f.year) tokens.push({ key: 'year', label: 'yil', value: String(f.year) })
    if (f.rating) tokens.push({ key: 'rating', label: 'reyting', value: `${f.rating},0+` })
    if (f.lang) {
        tokens.push({
            key: 'lang',
            label: 'ovoz',
            value: LANGUAGES.find((l) => l.value === f.lang)?.label ?? f.lang,
        })
    }

    return (
        <div className="results__bar">
            <p className="holdings">
                <span className="holdings__n">{groupDigits(count)}</span>
                <span className="holdings__unit">ta film</span>
                <span className="holdings__state">{hasMore ? 'yana bor' : "to'liq"}</span>
            </p>

            {tokens.length > 0 && (
                <div className="cut">
                    {tokens.map((t) => (
                        <Link
                            key={t.key}
                            className="cut__token"
                            to={clearCut(sp, t.key)}
                            aria-label={`${t.label}: ${t.value} — filtrni olib tashlash`}
                        >
                            <span className="cut__key">{t.label}</span>
                            {t.value}
                            <span className="cut__x" aria-hidden="true">
                                ✕
                            </span>
                        </Link>
                    ))}
                </div>
            )}

            <button type="button" className="rail__toggle" onClick={onOpenFilters}>
                <FiltersIcon />
                Filtrlar{tokens.length > 0 ? ` (${tokens.length})` : ''}
            </button>

            <div className="sort" role="group" aria-label="Saralash">
                {SORTS.map((o) => (
                    <Link
                        key={o.value}
                        to={toggleCut(sp, 'sort', o.value)}
                        className={`sort__btn${sort === o.value ? ' is-on' : ''}`}
                        aria-current={sort === o.value ? 'true' : undefined}
                    >
                        {o.label}
                    </Link>
                ))}
            </div>
        </div>
    )
}
