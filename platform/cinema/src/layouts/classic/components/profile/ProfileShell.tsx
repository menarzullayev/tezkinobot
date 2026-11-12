import { Link } from 'react-router-dom'
import { useActiveProfile } from '../../../../lib/profiles'
import type { ReactNode } from 'react'

export type ProfileTab = 'account' | 'members' | 'subscription' | 'library' | 'settings' | 'security'

const TABS: { id: ProfileTab; label: string }[] = [
    { id: 'account', label: 'Hisob' },
    { id: 'members', label: 'Profillar' },
    { id: 'subscription', label: 'Obuna' },
    { id: 'library', label: 'Kutubxona' },
    { id: 'settings', label: 'Sozlamalar' },
    { id: 'security', label: 'Xavfsizlik' },
]

interface Props {
    tab: ProfileTab
    children: ReactNode
}

export default function ProfileShell({ tab, children }: Props) {
    const active = useActiveProfile()

    return (
        <div className="profile-root">
            <header className="profile-top">
                <Link to="/" className="profile-top__brand" aria-label="Tezkino bosh sahifa">
                    <span className="sidebar__dot" aria-hidden="true" />
                    <span>Tezkino · Hisob</span>
                </Link>
                {active && (
                    <div className="profile-top__chip" title="Faol profil">
                        <span className="profile-top__chip-swatch" style={{ background: active.color }} />
                        Hozir: {active.name}
                    </div>
                )}
            </header>
            <div className="profile-shell">
                <nav className="profile-nav" aria-label="Hisob bo‘limlari">
                    <div className="profile-nav__label">Navigatsiya</div>
                    {TABS.map((t) => (
                        <Link
                            key={t.id}
                            to={`/profile?tab=${t.id}`}
                            className={`profile-nav__link${tab === t.id ? ' is-active' : ''}`}
                            aria-current={tab === t.id ? 'page' : undefined}
                        >
                            {t.label}
                        </Link>
                    ))}
                </nav>
                <main className="profile-main">{children}</main>
            </div>
        </div>
    )
}
