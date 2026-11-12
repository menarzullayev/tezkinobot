import { Link, useSearchParams } from 'react-router-dom'
import { YEARS } from '../../../lib/taxonomy'
import { readBrowseFilters, toggleHref } from '../../../lib/browseParams'

/** Year filter chip row. Each chip toggles the `year` browse param. */
export default function YearChips() {
    const [sp] = useSearchParams()
    const { year } = readBrowseFilters(sp)

    return (
        <section className="browse-section">
            <div className="browse-section__label">Yillar</div>
            <div className="chip-row">
                {YEARS.map((y) => {
                    const active = year === y
                    return (
                        <Link
                            key={y}
                            to={toggleHref(sp, 'year', String(y))}
                            className={`chip glass glass--thin glass--interactive${
                                active ? ' is-active glass--accent' : ''
                            }`}
                            data-glass
                            aria-current={active ? 'true' : undefined}
                        >
                            {y}
                        </Link>
                    )
                })}
            </div>
        </section>
    )
}
