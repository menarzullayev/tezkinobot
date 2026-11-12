import { useEffect } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { CONTENT_TYPES, GENRES } from '../../../lib/taxonomy'
import { hasActiveFilter, readBrowseFilters, toggleHref } from '../../../lib/browseParams'
import { toggleTheme, useTheme } from '../../../lib/theme'

interface SidebarProps {
    /** Whether the mobile off-canvas drawer is open (ignored on desktop where the rail is static). */
    open: boolean
    /** Close the mobile drawer (fired on backdrop click, Escape, and any navigation). */
    onClose: () => void
}

const HomeIcon = () => (
    <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M3 11l9-8 9 8M5 9.5V21h14V9.5" />
    </svg>
)
const HeartIcon = () => (
    <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M12 21s-7-4.5-9.5-9C1 9 2.5 5.3 6 5.3c2 0 3.2 1.3 4 2.4.8-1.1 2-2.4 4-2.4 3.5 0 5 3.7 3.5 6.7C19 16.5 12 21 12 21z" />
    </svg>
)
const ContinueIcon = () => (
    <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M21 12a9 9 0 1 1-3-6.7M21 4v4h-4" />
        <path d="M12 8v4l3 2" />
    </svg>
)
const LiveIcon = () => (
    <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <rect x="3" y="6" width="18" height="12" rx="2" />
        <path d="M8 18v2M16 18v2M12 10v4M10 12h4" />
    </svg>
)
const SunIcon = () => (
    <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <circle cx="12" cy="12" r="4.5" />
        <path d="M12 2v2M12 20v2M4 12H2M22 12h-2M5 5l1.5 1.5M17.5 17.5 19 19M19 5l-1.5 1.5M6.5 17.5 5 19" />
    </svg>
)
const MoonIcon = () => (
    <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M21 12.8A8.5 8.5 0 1 1 11.2 3a6.5 6.5 0 0 0 9.8 9.8z" />
    </svg>
)

/** Left navigation rail: logo, primary nav, content-type + genre sections, theme toggle.
 *  On mobile it renders as an off-canvas drawer (open/onClose); navigation closes it. */
export default function Sidebar({ open, onClose }: SidebarProps) {
    const location = useLocation()
    const [sp] = useSearchParams()
    const theme = useTheme()

    const onHome = location.pathname === '/'
    const filters = readBrowseFilters(sp)
    const homeActive = onHome && !hasActiveFilter(filters)

    // Close the mobile drawer on Escape (no-op on desktop where it never opens).
    useEffect(() => {
        if (!open) return
        const onKey = (e: KeyboardEvent) => {
            if (e.key === 'Escape') onClose()
        }
        document.addEventListener('keydown', onKey)
        return () => document.removeEventListener('keydown', onKey)
    }, [open, onClose])

    return (
        <>
            {open && <div className="sidebar-backdrop" onClick={onClose} aria-hidden="true" />}
            <aside
                className={`sidebar glass glass--regular glass--lens${open ? ' sidebar--open' : ''}`}
                data-glass
                aria-label="Asosiy menyu"
            >
            <Link to="/" className="sidebar__logo" aria-label="Tezkino bosh sahifa" onClick={onClose}>
                <span className="sidebar__dot" aria-hidden="true" />
                <span className="sidebar__word">Tezkino</span>
            </Link>

            <Link to="/" className={`navitem${homeActive ? ' is-active' : ''}`} aria-current={homeActive ? 'page' : undefined} onClick={onClose}>
                <HomeIcon />
                Bosh sahifa
            </Link>
            <Link
                to="/favorites"
                className={`navitem${location.pathname === '/favorites' ? ' is-active' : ''}`}
                aria-current={location.pathname === '/favorites' ? 'page' : undefined}
                onClick={onClose}
            >
                <HeartIcon />
                Sevimlilar
            </Link>
            <Link
                to="/continue"
                className={`navitem${location.pathname === '/continue' ? ' is-active' : ''}`}
                aria-current={location.pathname === '/continue' ? 'page' : undefined}
                onClick={onClose}
            >
                <ContinueIcon />
                Davom ettirish
            </Link>
            <Link
                to="/live"
                className={`navitem${location.pathname.startsWith('/live') ? ' is-active' : ''}`}
                aria-current={location.pathname.startsWith('/live') ? 'page' : undefined}
                onClick={onClose}
            >
                <LiveIcon />
                Jonli TV
            </Link>

            <div className="sidebar__section">Bo‘limlar</div>
            {CONTENT_TYPES.map(({ type, label }) => {
                const active = onHome && filters.contentType === type
                return (
                    <Link
                        key={type}
                        to={toggleHref(sp, 'type', type)}
                        className={`navitem${active ? ' is-active' : ''}`}
                        aria-current={active ? 'true' : undefined}
                        onClick={onClose}
                    >
                        <span className="navitem__bullet" aria-hidden="true">
                            <i />
                        </span>
                        {label}
                    </Link>
                )
            })}

            <div className="sidebar__section">Maxsus</div>
            {(
                [
                    { key: 'genre' as const, value: 'Treyler', label: 'Treylerlar' },
                    { key: 'lang' as const, value: 'russian', label: 'Xorij kinolar' },
                    { key: 'lang' as const, value: 'english', label: 'Inglizcha' },
                ] as const
            ).map((item) => {
                const active =
                    onHome &&
                    (item.key === 'genre'
                        ? filters.genre === item.value
                        : filters.language === item.value)
                return (
                    <Link
                        key={`${item.key}-${item.value}`}
                        to={toggleHref(sp, item.key, item.value)}
                        className={`navitem${active ? ' is-active' : ''}`}
                        aria-current={active ? 'true' : undefined}
                        onClick={onClose}
                    >
                        <span className="navitem__bullet" aria-hidden="true">
                            <i />
                        </span>
                        {item.label}
                    </Link>
                )
            })}

            <div className="sidebar__section">Janrlar</div>
            {GENRES.map((g) => {
                const active = onHome && filters.genre === g.label
                return (
                    <Link
                        key={g.label}
                        to={toggleHref(sp, 'genre', g.label)}
                        className={`navitem${active ? ' is-active' : ''}`}
                        aria-current={active ? 'true' : undefined}
                        onClick={onClose}
                    >
                        <span className="navitem__bullet" aria-hidden="true">
                            <i />
                        </span>
                        {g.label}
                    </Link>
                )
            })}

            <div className="sidebar__theme">
                <button type="button" className="navitem" onClick={toggleTheme}>
                    {theme === 'dark' ? <SunIcon /> : <MoonIcon />}
                    {theme === 'dark' ? 'Kunduzgi ko‘rinish' : 'Tungi ko‘rinish'}
                </button>
            </div>
            </aside>
        </>
    )
}
