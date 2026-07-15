import { Link } from 'react-router-dom'

/**
 * /continue — "Davom ettirish". There is no server-side watch-progress yet, so this
 * is a deliberate, tasteful empty state rather than fabricated resume data.
 */
export default function ContinuePage() {
    return (
        <div className="content" style={{ paddingTop: 24 }}>
            <div className="result-head">
                <h2>Davom ettirish</h2>
            </div>
            <div className="empty-editorial">
                <div className="empty-editorial__title">Hali boshlanmagan</div>
                <p>Biror filmni tomosha qilishni boshlang — u shu yerda davom ettiriladi.</p>
                <Link to="/" className="empty-editorial__btn">
                    Barcha filmlar
                </Link>
            </div>
        </div>
    )
}
