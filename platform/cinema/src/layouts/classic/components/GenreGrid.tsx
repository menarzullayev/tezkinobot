import { Link, useSearchParams } from 'react-router-dom'
import { GENRES } from '../../../lib/taxonomy'
import { readBrowseFilters, toggleHref } from '../../../lib/browseParams'

/** Genre icon grid. Each tile toggles the `genre` browse param. */
export default function GenreGrid() {
    const [sp] = useSearchParams()
    const { genre } = readBrowseFilters(sp)

    return (
        <section className="browse-section">
            <div className="browse-section__label">Janrlar</div>
            <div className="genre-grid">
                {GENRES.map((g) => {
                    const active = genre === g.label
                    return (
                        <Link
                            key={g.label}
                            to={toggleHref(sp, 'genre', g.label)}
                            className={`genre${active ? ' is-active' : ''}`}
                            aria-current={active ? 'true' : undefined}
                        >
                            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                                <path d={g.d} />
                            </svg>
                            <span>{g.label}</span>
                        </Link>
                    )
                })}
            </div>
        </section>
    )
}
