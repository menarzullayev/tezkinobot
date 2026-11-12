import { useCallback, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import ProfileShell, { type ProfileTab } from '../components/profile/ProfileShell'
import ProfileLoginGate from '../components/profile/ProfileLoginGate'
import ProfileAccount from '../components/profile/ProfileAccount'
import ProfileMembers from '../components/profile/ProfileMembers'
import ProfileSubscription from '../components/profile/ProfileSubscription'
import ProfileLibrary from '../components/profile/ProfileLibrary'
import ProfileSettings from '../components/profile/ProfileSettings'
import ProfileSecurity from '../components/profile/ProfileSecurity'
import { currentWebUser, knownWebUser, type WebUser } from '../../../lib/webSession'
import { getTelegramInitData } from '../../../lib/telegram'
import { pullProfiles } from '../../../lib/profiles'
import { syncLibraryForActiveProfile } from '../../../lib/useServerSync'
import { hasIdentity } from '../../../lib/identity'
import '../styles/profile.css'

const TABS: ProfileTab[] = ['account', 'members', 'subscription', 'library', 'settings', 'security']

function parseTab(raw: string | null): ProfileTab {
    if (raw && (TABS as string[]).includes(raw)) return raw as ProfileTab
    return 'account'
}

/** Mini-App: initData exists but no web cookie — still treat as authenticated for profile APIs. */
function miniAppAuthed(): boolean {
    return Boolean(getTelegramInitData())
}

export default function ProfilePage() {
    const [sp] = useSearchParams()
    const tab = useMemo(() => parseTab(sp.get('tab')), [sp])
    const [user, setUser] = useState<WebUser | null>(() => knownWebUser())
    const [ready, setReady] = useState(false)

    useEffect(() => {
        let cancelled = false
        ;(async () => {
            try {
                const web = await currentWebUser()
                if (cancelled) return
                if (web) {
                    setUser(web)
                    await Promise.allSettled([pullProfiles(), syncLibraryForActiveProfile()])
                } else if (miniAppAuthed()) {
                    // Synthetic display user from initData (no photo/name required for shell)
                    try {
                        const raw = new URLSearchParams(getTelegramInitData()!).get('user')
                        const parsed = raw
                            ? (JSON.parse(raw) as { id: number; username?: string; first_name?: string })
                            : null
                        if (parsed?.id) {
                            setUser({
                                telegram_id: parsed.id,
                                username: parsed.username ?? null,
                                first_name: parsed.first_name ?? null,
                            })
                        }
                    } catch {
                        setUser({ telegram_id: 0, username: null, first_name: 'Telegram' })
                    }
                    await Promise.allSettled([pullProfiles(), syncLibraryForActiveProfile()])
                } else {
                    setUser(null)
                }
            } catch {
                if (!cancelled) setUser(null)
            } finally {
                if (!cancelled) setReady(true)
            }
        })()
        return () => {
            cancelled = true
        }
    }, [])

    const onLogin = useCallback(async (u: WebUser) => {
        setUser(u)
        await pullProfiles()
        await syncLibraryForActiveProfile()
    }, [])

    if (!ready) {
        return (
            <div className="profile-root">
                <div className="profile-gate">
                    <p className="profile-meta__sub">Yuklanmoqda…</p>
                </div>
            </div>
        )
    }

    if (!user && !hasIdentity()) {
        return (
            <div className="profile-root">
                <header className="profile-top">
                    <a href="/" className="profile-top__brand">
                        <span className="sidebar__dot" aria-hidden="true" />
                        <span>Tezkino · Hisob</span>
                    </a>
                </header>
                <ProfileLoginGate onSuccess={onLogin} />
            </div>
        )
    }

    const displayUser = user ?? { telegram_id: 0, username: null, first_name: 'Foydalanuvchi' }

    return (
        <ProfileShell tab={tab}>
            {tab === 'account' && <ProfileAccount user={displayUser} />}
            {tab === 'members' && <ProfileMembers />}
            {tab === 'subscription' && <ProfileSubscription />}
            {tab === 'library' && <ProfileLibrary />}
            {tab === 'settings' && <ProfileSettings />}
            {tab === 'security' && <ProfileSecurity />}
        </ProfileShell>
    )
}
