import type { WebUser } from '../../../../lib/webSession'
import { useActiveProfile } from '../../../../lib/profiles'

export default function ProfileAccount({ user }: { user: WebUser }) {
    const active = useActiveProfile()
    const initial = (user.first_name || user.username || 'T').slice(0, 1).toUpperCase()
    const accent = active?.color ?? '#c96442'

    return (
        <section>
            <h1 className="profile-section__title">Hisob</h1>
            <p className="profile-section__lead">Telegram orqali bog‘langan asosiy hisob ma’lumotlari.</p>
            <div className="profile-card">
                <div className="profile-card__row">
                    <div className="profile-avatar" style={{ background: accent }} aria-hidden="true">
                        {initial}
                    </div>
                    <div>
                        <p className="profile-meta__name">{user.first_name || 'Foydalanuvchi'}</p>
                        <p className="profile-meta__sub">
                            {user.username ? `@${user.username}` : 'Username yo‘q'} · ID {user.telegram_id}
                        </p>
                        <span className="profile-badge">Telegram orqali kirilgan</span>
                    </div>
                </div>
            </div>
        </section>
    )
}
