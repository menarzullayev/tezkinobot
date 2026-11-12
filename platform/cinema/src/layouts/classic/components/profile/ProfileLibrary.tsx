import { Link } from 'react-router-dom'
import { useFavorites } from '../../../../lib/favorites'
import { useResumeList } from '../../../../lib/resume'
import { useActiveProfile } from '../../../../lib/profiles'

export default function ProfileLibrary() {
    const favs = useFavorites()
    const resume = useResumeList()
    const active = useActiveProfile()

    return (
        <section>
            <h1 className="profile-section__title">Kutubxona</h1>
            <p className="profile-section__lead">
                {active ? (
                    <>
                        <strong style={{ color: 'var(--pf-ink)' }}>{active.name}</strong> profilining sevimlilari va
                        davom ettirish ro‘yxati.
                    </>
                ) : (
                    'Faol profil kutubxonasi.'
                )}
            </p>
            <div className="profile-card profile-lib-links">
                <Link to="/favorites" className="profile-lib-link">
                    <span>Sevimlilar</span>
                    <span>{favs.length} ta</span>
                </Link>
                <Link to="/continue" className="profile-lib-link">
                    <span>Davom ettirish</span>
                    <span>{resume.length} ta</span>
                </Link>
            </div>
        </section>
    )
}
