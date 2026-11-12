import AppearanceButton from '../../../components/AppearanceButton'
import { useEffect, useState, type FormEvent } from 'react'
import { Link, NavLink, useNavigate, useSearchParams, useLocation } from 'react-router-dom'

const SearchIcon = () => (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
        <circle cx="11" cy="11" r="7" />
        <path d="m20 20-3.4-3.4" />
    </svg>
)

/**
 * The archive's top bar: shelf mark, search field, standing sections.
 *
 * One 52px band of hairline-separated cells — the same grammar as the filter
 * rail below it, so the whole chrome reads as a single apparatus. The active
 * section inverts; nothing here carries colour.
 */
export default function TopBar() {
    const navigate = useNavigate()
    const location = useLocation()
    const [sp] = useSearchParams()
    const urlQuery = location.pathname === '/search' ? sp.get('q') ?? '' : ''

    const [value, setValue] = useState(urlQuery)
    const [lang, setLang] = useState<'uz' | 'ru'>(() => {
        try {
            return localStorage.getItem('tezkino.lang') === 'ru' ? 'ru' : 'uz'
        } catch {
            return 'uz'
        }
    })

    // Keep the field in sync with the URL when the search route drives it.
    useEffect(() => {
        setValue(urlQuery)
    }, [urlQuery])

    const submit = (e: FormEvent) => {
        e.preventDefault()
        const q = value.trim()
        navigate(q ? `/search?q=${encodeURIComponent(q)}` : '/search')
    }

    const pickLang = (next: 'uz' | 'ru') => {
        setLang(next)
        try {
            localStorage.setItem('tezkino.lang', next)
        } catch {
            /* storage disabled — the in-memory choice still applies */
        }
    }

    const navClass = ({ isActive }: { isActive: boolean }) => `bar__link${isActive ? ' is-active' : ''}`

    return (
        <header className="bar">
            <Link to="/" className="bar__brand" aria-label="Tezkino arxiv — bosh sahifa">
                <span className="bar__mark">Tezkino</span>
                <span className="bar__collection">arxiv</span>
            </Link>

            <form className="bar__search" role="search" onSubmit={submit}>
                <span className="bar__search-icon" aria-hidden="true">
                    <SearchIcon />
                </span>
                <input
                    type="search"
                    value={value}
                    onChange={(e) => setValue(e.target.value)}
                    placeholder="Nom bo'yicha qidirish"
                    aria-label="Katalogdan qidirish"
                />
            </form>

            <nav className="bar__nav" aria-label="Bo'limlar">
                <NavLink to="/favorites" className={navClass}>
                    Sevimlilar
                </NavLink>
                <NavLink to="/continue" className={navClass}>
                    Davom ettirish
                </NavLink>
                <NavLink to="/live" className={({ isActive }) => `${navClass({ isActive })} bar__link--live`}>
                    <span className="bar__live-dot" aria-hidden="true" />
                    Jonli TV
                </NavLink>
            </nav>

            <div className="seg" role="group" aria-label="Matn tili">
                <button
                    type="button"
                    className={`seg__btn${lang === 'uz' ? ' is-active' : ''}`}
                    aria-pressed={lang === 'uz'}
                    onClick={() => pickLang('uz')}
                >
                    UZ
                </button>
                <button
                    type="button"
                    className={`seg__btn${lang === 'ru' ? ' is-active' : ''}`}
                    aria-pressed={lang === 'ru'}
                    onClick={() => pickLang('ru')}
                >
                    RU
                </button>
            </div>

            <AppearanceButton />
        </header>
    )
}
