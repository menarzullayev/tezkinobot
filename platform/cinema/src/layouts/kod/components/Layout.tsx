import AppearanceButton from '../../../components/AppearanceButton'
import type { ReactNode } from 'react'
import { Link, NavLink } from 'react-router-dom'
import Footer from './Footer'

const NAV = [
    { to: '/favorites', label: 'Sevimlilar' },
    { to: '/continue', label: 'Davom ettirish' },
]

/**
 * Kiosk shell — a thin fascia, the routed panel, and a plate at the bottom.
 *
 * There is no sidebar and no top-bar search field: on this concept the command bar owns the page,
 * and a second search box in the chrome would compete with it for the same job. Every route below
 * the fascia is one centred column, the way a kiosk screen is.
 */
export default function Layout({ children }: { children: ReactNode }) {
    return (
        <div className="kiosk">
            <header className="fascia">
                <div className="fascia__inner">
                    <Link to="/" className="fascia__brand">
                        <span className="fascia__mark">TEZKINO</span>
                        <span className="fascia__sub">kassa</span>
                    </Link>

                    <nav className="fascia__nav" aria-label="Asosiy menyu">
                        {NAV.map((n) => (
                            <NavLink
                                key={n.to}
                                to={n.to}
                                className={({ isActive }) => `fnav${isActive ? ' is-on' : ''}`}
                            >
                                {n.label}
                            </NavLink>
                        ))}
                        <NavLink
                            to="/live"
                            className={({ isActive }) => `fnav fnav--live${isActive ? ' is-on' : ''}`}
                        >
                            <span className="livedot" aria-hidden="true" />
                            Jonli TV
                        </NavLink>
                        <AppearanceButton />
                    </nav>
                </div>
            </header>

            <main className="kiosk__main">{children}</main>
            <Footer />
        </div>
    )
}
