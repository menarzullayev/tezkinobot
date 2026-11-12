import { useEffect, useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import AppearanceButton from '../../../components/AppearanceButton'
import { hasActiveFilter, readBrowseFilters } from '../../../lib/browseParams'

const SearchIcon = () => (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
        <circle cx="11" cy="11" r="7" />
        <path d="m20 20-3.4-3.4" />
    </svg>
)
const HeartIcon = () => (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M12 21s-7-4.5-9.5-9C1 9 2.5 5.3 6 5.3c2 0 3.2 1.3 4 2.4.8-1.1 2-2.4 4-2.4 3.5 0 5 3.7 3.5 6.7C19 16.5 12 21 12 21z" />
    </svg>
)
const ClockIcon = () => (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M21 12a9 9 0 1 1-3-6.7M21 4v4h-4M12 8v4l3 2" />
    </svg>
)
const TvIcon = () => (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <rect x="3" y="7" width="18" height="12" rx="2" />
        <path d="m8 3 4 4 4-4" />
    </svg>
)
const FilterIcon = () => (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
        <path d="M4 7h10M18 7h2M4 12h4M12 12h8M4 17h9M17 17h3" />
        <circle cx="16" cy="7" r="2" />
        <circle cx="10" cy="12" r="2" />
        <circle cx="15" cy="17" r="2" />
    </svg>
)

/**
 * The 56px bar — logo, search, and the three places a viewer goes that are not a film.
 *
 * Concept A has no sidebar: a permanent 248px navigation rail spends a fifth of the
 * screen on links to pages nobody opens, and every pixel it takes is a poster the
 * viewer does not see. Genre and year filtering moved into a sheet, reachable from
 * here, so the home page can be nothing but artwork.
 *
 * Over the hero the bar dissolves into the poster; a few pixels of scroll bring the
 * canvas back under it.
 */
export default function TopBar({ onOpenFilter }: { onOpenFilter: () => void }) {
    const navigate = useNavigate()
    const location = useLocation()
    const [sp] = useSearchParams()
    const urlQuery = location.pathname === '/search' ? sp.get('q') ?? '' : ''
    const [value, setValue] = useState(urlQuery)
    const [scrolled, setScrolled] = useState(false)

    // The hero only exists on an unfiltered home, so that is the only place the bar goes clear.
    const overHero = location.pathname === '/' && !hasActiveFilter(readBrowseFilters(sp))

    useEffect(() => {
        setValue(urlQuery)
    }, [urlQuery])

    useEffect(() => {
        const onScroll = () => setScrolled(window.scrollY > 40)
        onScroll()
        window.addEventListener('scroll', onScroll, { passive: true })
        return () => window.removeEventListener('scroll', onScroll)
    }, [])

    const submit = (e: FormEvent) => {
        e.preventDefault()
        const q = value.trim()
        navigate(q ? `/search?q=${encodeURIComponent(q)}` : '/search')
    }

    const clear = overHero && !scrolled
    const isFav = location.pathname === '/favorites'
    const isCont = location.pathname === '/continue'
    const isLive = location.pathname.startsWith('/live')

    return (
        <header className={`topbar${clear ? ' is-clear' : ''}${scrolled ? ' is-solid' : ''}`}>
            {/* The dot is the mark; on a phone the wordmark drops away and the dot alone
                stays as the home link (the aria-label carries the name either way). */}
            <Link to="/" className="topbar__brand" aria-label="Tezkino — bosh sahifa">
                <span className="topbar__dot" aria-hidden="true" />
                <span className="topbar__word">Tezkino</span>
            </Link>

            <form className="topsearch" role="search" onSubmit={submit}>
                <SearchIcon />
                <input
                    type="search"
                    value={value}
                    onChange={(e) => setValue(e.target.value)}
                    placeholder="Film nomi yoki kod"
                    aria-label="Qidiruv"
                />
            </form>

            <nav className="topbar__right" aria-label="Bo'limlar">
                {location.pathname === '/' && (
                    <button type="button" className="iconbtn" onClick={onOpenFilter}>
                        <FilterIcon />
                        <span className="iconbtn__label">Filtr</span>
                    </button>
                )}
                <Link
                    to="/favorites"
                    className={`iconbtn${isFav ? ' is-active' : ''}`}
                    aria-current={isFav ? 'page' : undefined}
                >
                    <HeartIcon />
                    <span className="iconbtn__label">Sevimlilar</span>
                </Link>
                <Link
                    to="/continue"
                    className={`iconbtn${isCont ? ' is-active' : ''}`}
                    aria-current={isCont ? 'page' : undefined}
                >
                    <ClockIcon />
                    <span className="iconbtn__label">Davom ettirish</span>
                </Link>
                <Link
                    to="/live"
                    className={`iconbtn${isLive ? ' is-active' : ''}`}
                    aria-current={isLive ? 'page' : undefined}
                >
                    <TvIcon />
                    <span className="iconbtn__pip" aria-hidden="true" />
                    <span className="iconbtn__label">Jonli TV</span>
                </Link>
                <AppearanceButton />
            </nav>
        </header>
    )
}
