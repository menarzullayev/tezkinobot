import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams, useLocation } from 'react-router-dom'
import { currentWebUser, knownWebUser, logoutWeb, type WebUser } from '../../../lib/webSession'
import { getTelegramInitData } from '../../../lib/telegram'
import { useActiveProfile } from '../../../lib/profiles'
import AppearanceButton from '../../../components/AppearanceButton'

type OpenMenu = 'notif' | 'avatar' | null

const SearchIcon = () => (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
        <circle cx="11" cy="11" r="7" />
        <path d="m20 20-3.4-3.4" />
    </svg>
)
const BellIcon = () => (
    <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.5 21a1.8 1.8 0 0 1-3 0" />
    </svg>
)

const MenuIcon = () => (
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
        <path d="M3 6h18M3 12h18M3 18h18" />
    </svg>
)

function resolveDisplayUser(): WebUser | null {
    const web = knownWebUser()
    if (web) return web
    const initData = getTelegramInitData()
    if (!initData) return null
    try {
        const raw = new URLSearchParams(initData).get('user')
        if (!raw) return null
        const parsed = JSON.parse(raw) as { id?: number; username?: string; first_name?: string }
        if (parsed.id == null) return null
        return {
            telegram_id: parsed.id,
            username: parsed.username ?? null,
            first_name: parsed.first_name ?? null,
        }
    } catch {
        return null
    }
}

/** Sticky top bar: mobile menu, search, lang, notifications, account menu (Profil / Chiqish). */
export default function TopBar({ onMenu }: { onMenu: () => void }) {
    const navigate = useNavigate()
    const location = useLocation()
    const [sp] = useSearchParams()
    const urlQuery = location.pathname === '/search' ? sp.get('q') ?? '' : ''
    const activeProfile = useActiveProfile()

    const [value, setValue] = useState(urlQuery)
    const [lang, setLang] = useState<'uz' | 'ru'>(() => {
        try {
            return localStorage.getItem('tezkino.lang') === 'ru' ? 'ru' : 'uz'
        } catch {
            return 'uz'
        }
    })
    const [open, setOpen] = useState<OpenMenu>(null)
    const [user, setUser] = useState<WebUser | null>(() => resolveDisplayUser())
    const rightRef = useRef<HTMLDivElement>(null)

    useEffect(() => {
        setValue(urlQuery)
    }, [urlQuery])

    useEffect(() => {
        let cancelled = false
        void currentWebUser().then((u) => {
            if (!cancelled) setUser(u ?? resolveDisplayUser())
        })
        return () => {
            cancelled = true
        }
    }, [])

    useEffect(() => {
        if (!open) return
        const onDown = (e: MouseEvent) => {
            if (rightRef.current && !rightRef.current.contains(e.target as Node)) setOpen(null)
        }
        document.addEventListener('mousedown', onDown)
        return () => document.removeEventListener('mousedown', onDown)
    }, [open])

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
            /* ignore */
        }
    }

    const onLogout = async () => {
        setOpen(null)
        await logoutWeb()
        setUser(null)
        navigate('/')
        window.location.reload()
    }

    const initial = (user?.first_name || user?.username || activeProfile?.name || 'M').slice(0, 1).toUpperCase()
    const avatarBg = activeProfile?.color
        ? activeProfile.color
        : 'radial-gradient(120% 85% at 30% 18%,#d97757,transparent 60%),linear-gradient(200deg,#c96442,#8a3f28)'

    return (
        <div className="topbar glass glass--regular glass--lens" data-glass>
            <div className="topbar__inner">
                <button type="button" className="topbar__menu" aria-label="Menyu" onClick={onMenu}>
                    <MenuIcon />
                </button>
                <Link to="/" className="topbar__brand" aria-label="Tezkino bosh sahifa">
                    <span className="sidebar__dot" aria-hidden="true" />
                    <span className="sidebar__word">Tezkino</span>
                </Link>

                <form className="topsearch" role="search" onSubmit={submit}>
                    <span className="topsearch__icon">
                        <SearchIcon />
                    </span>
                    <input
                        type="search"
                        value={value}
                        onChange={(e) => setValue(e.target.value)}
                        placeholder="Qidiruv uchun yozing, masalan: Qora tulpor…"
                        aria-label="Qidiruv"
                    />
                </form>

                <div className="topbar__right" ref={rightRef}>
                    <AppearanceButton />
                    {activeProfile && (
                        <Link to="/profile?tab=members" className="topbar__profile-chip" title="Faol profil">
                            <span className="topbar__profile-swatch" style={{ background: activeProfile.color }} />
                            <span className="topbar__profile-name">{activeProfile.name}</span>
                        </Link>
                    )}

                    <div className="lang-toggle" role="group" aria-label="Til">
                        <button
                            type="button"
                            className={`langbtn${lang === 'uz' ? ' is-active' : ''}`}
                            aria-pressed={lang === 'uz'}
                            onClick={() => pickLang('uz')}
                        >
                            UZ
                        </button>
                        <button
                            type="button"
                            className={`langbtn${lang === 'ru' ? ' is-active' : ''}`}
                            aria-pressed={lang === 'ru'}
                            onClick={() => pickLang('ru')}
                        >
                            RU
                        </button>
                    </div>

                    <div className="icon-wrap">
                        <button
                            type="button"
                            className="icon-btn"
                            aria-label="Bildirishnomalar"
                            aria-expanded={open === 'notif'}
                            onClick={() => setOpen(open === 'notif' ? null : 'notif')}
                        >
                            <BellIcon />
                        </button>
                        {open === 'notif' && (
                            <div className="menu-pop" role="menu">
                                <div className="menu-pop__title">Bildirishnomalar</div>
                                <p className="menu-pop__note">Hozircha yangi bildirishnoma yo‘q.</p>
                            </div>
                        )}
                    </div>

                    <div className="icon-wrap">
                        <button
                            type="button"
                            className="avatar"
                            aria-label="Hisob"
                            aria-expanded={open === 'avatar'}
                            style={{ background: avatarBg }}
                            onClick={() => setOpen(open === 'avatar' ? null : 'avatar')}
                        >
                            {initial}
                        </button>
                        {open === 'avatar' && (
                            <div className="menu-pop" role="menu">
                                <div className="menu-pop__title">
                                    {user
                                        ? user.first_name || (user.username ? `@${user.username}` : 'Hisob')
                                        : 'Mehmon'}
                                </div>
                                {activeProfile && (
                                    <p className="menu-pop__note" style={{ marginBottom: '0.5rem' }}>
                                        Hozir: {activeProfile.name}
                                    </p>
                                )}
                                <div className="menu-pop__actions">
                                    <Link
                                        to="/profile"
                                        className="menu-pop__action"
                                        role="menuitem"
                                        onClick={() => setOpen(null)}
                                    >
                                        Profil
                                    </Link>
                                    {user && (
                                        <button
                                            type="button"
                                            className="menu-pop__action"
                                            role="menuitem"
                                            onClick={() => void onLogout()}
                                        >
                                            Chiqish
                                        </button>
                                    )}
                                </div>
                                {!user && (
                                    <p className="menu-pop__note">Kirish uchun Profilni oching.</p>
                                )}
                            </div>
                        )}
                    </div>
                </div>
            </div>
        </div>
    )
}
