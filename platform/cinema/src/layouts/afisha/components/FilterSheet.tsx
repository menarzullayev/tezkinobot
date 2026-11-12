import { useEffect, useRef } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { CONTENT_TYPES, GENRES, YEARS } from '../lib/taxonomy'
import { hasActiveFilter, readBrowseFilters, toggleHref } from '../../../lib/browseParams'

const LANGS = [
    { value: 'uzbek', label: "O'zbekcha" },
    { value: 'russian', label: 'Ruscha' },
    { value: 'english', label: 'Inglizcha' },
]

/**
 * Genre / year / type filtering, moved off the home page into a sheet.
 *
 * On the old home an icon grid of 17 genres and a row of year chips sat between the hero
 * and the first rail — a block of controls where posters should be. Filtering is a task a
 * viewer performs occasionally and deliberately; it does not need to be resident. Here it
 * gets more room than it had, and the home page gets its artwork back.
 *
 * Each control is a <Link> that toggles one browse param and preserves the others, so the
 * filter state stays in the URL and is shareable (lib/browseParams).
 */
export default function FilterSheet({ onClose }: { onClose: () => void }) {
    const [sp] = useSearchParams()
    const filters = readBrowseFilters(sp)
    const active = hasActiveFilter(filters)
    const closeRef = useRef<HTMLButtonElement>(null)

    useEffect(() => {
        const onKey = (e: KeyboardEvent) => {
            if (e.key === 'Escape') onClose()
        }
        document.addEventListener('keydown', onKey)
        closeRef.current?.focus()
        return () => document.removeEventListener('keydown', onKey)
    }, [onClose])

    return (
        <>
            <div className="sheet-backdrop" onClick={onClose} aria-hidden="true" />
            <aside className="sheet" role="dialog" aria-modal="true" aria-labelledby="filter-title">
                <div className="sheet__head">
                    <h2 className="sheet__title" id="filter-title">
                        Filtr
                    </h2>
                    <button ref={closeRef} type="button" className="iconbtn" onClick={onClose}>
                        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
                            <path d="M6 6l12 12M18 6 6 18" />
                        </svg>
                        <span className="sr-only">Yopish</span>
                    </button>
                </div>

                <div className="sheet__body">
                    <div className="sheet__group">
                        <p className="eyebrow">Turi</p>
                        <div className="sheet__chips">
                            {CONTENT_TYPES.map(({ type, label }) => (
                                <Link
                                    key={type}
                                    to={toggleHref(sp, 'type', type)}
                                    className={`chip${filters.contentType === type ? ' is-active' : ''}`}
                                    aria-current={filters.contentType === type ? 'true' : undefined}
                                >
                                    {label}
                                </Link>
                            ))}
                        </div>
                    </div>

                    <div className="sheet__group">
                        <p className="eyebrow">Til</p>
                        <div className="sheet__chips">
                            {LANGS.map(({ value, label }) => (
                                <Link
                                    key={value}
                                    to={toggleHref(sp, 'lang', value)}
                                    className={`chip${filters.language === value ? ' is-active' : ''}`}
                                    aria-current={filters.language === value ? 'true' : undefined}
                                >
                                    {label}
                                </Link>
                            ))}
                        </div>
                    </div>

                    <div className="sheet__group">
                        <p className="eyebrow">Yil</p>
                        <div className="sheet__chips">
                            {YEARS.map((y) => (
                                <Link
                                    key={y}
                                    to={toggleHref(sp, 'year', String(y))}
                                    className={`chip${filters.year === y ? ' is-active' : ''}`}
                                    aria-current={filters.year === y ? 'true' : undefined}
                                >
                                    {y}
                                </Link>
                            ))}
                        </div>
                    </div>

                    <div className="sheet__group">
                        <p className="eyebrow">Janr</p>
                        <div className="sheet__chips">
                            {GENRES.map((g) => (
                                <Link
                                    key={g}
                                    to={toggleHref(sp, 'genre', g)}
                                    className={`chip${filters.genre === g ? ' is-active' : ''}`}
                                    aria-current={filters.genre === g ? 'true' : undefined}
                                >
                                    {g}
                                </Link>
                            ))}
                        </div>
                    </div>
                </div>

                <div className="sheet__foot">
                    {active && (
                        <Link to="/" className="btn btn--ghost" onClick={onClose}>
                            Tozalash
                        </Link>
                    )}
                    <button type="button" className="btn btn--primary" onClick={onClose}>
                        Ko'rish
                    </button>
                </div>
            </aside>
        </>
    )
}
