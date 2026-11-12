import { useNavigate } from 'react-router-dom'
import { logoutWeb } from '../../../../lib/webSession'

export default function ProfileSecurity() {
    const navigate = useNavigate()

    const onLogout = async () => {
        await logoutWeb()
        navigate('/profile', { replace: true })
        window.location.reload()
    }

    return (
        <section>
            <h1 className="profile-section__title">Xavfsizlik</h1>
            <p className="profile-section__lead">Sessiya Telegram Login Widget orqali ochilgan.</p>
            <div className="profile-card">
                <p className="profile-meta__sub" style={{ marginBottom: '1rem' }}>
                    Chiqish faqat shu brauzerdagi sessiyani yopadi. Telegram akkauntingiz o‘zgarmaydi.
                </p>
                <button type="button" className="profile-btn profile-btn--danger" onClick={() => void onLogout()}>
                    Chiqish
                </button>
            </div>
        </section>
    )
}
