import { Link } from 'react-router-dom'
import type { CatalogItem } from '../../../lib/api'
import { useResumeList, type ResumeItem } from '../../../lib/resume'
import PosterCard from '../components/PosterCard'

/** Rebuild a CatalogItem good enough for the poster from the stored resume snapshot. */
function toCatalogItem(r: ResumeItem): CatalogItem {
    return {
        id: r.id,
        content_type: r.content_type,
        numeric_id: r.numeric_id,
        custom_code: r.custom_code,
        title: r.title,
        description: null,
        file_type: r.file_type,
        rating: r.rating,
        views_count: 0,
        genre: r.genre,
        release_year: r.release_year,
        country: null,
        thumbnail_file_id: null,
        language: '',
        is_published: true,
        poster_url: r.poster_url ?? null,
    }
}

/** Watched percentage (0 when the browser never reported a duration). */
function percent(r: ResumeItem): number {
    return r.duration > 0 ? Math.min(100, Math.round((r.position / r.duration) * 100)) : 0
}

/**
 * /continue — "Davom ettirish". Backed by client-side watch progress (localStorage);
 * the inline player records position, and each card resumes at the same title.
 */
export default function ContinuePage() {
    const resume = useResumeList()

    return (
        <div className="content" style={{ paddingTop: 24 }}>
            <div className="result-head">
                <h2>Davom ettirish</h2>
                {resume.length > 0 && (
                    <div className="result-head__right">
                        <span className="result-head__count">{resume.length} ta</span>
                    </div>
                )}
            </div>

            {resume.length === 0 ? (
                <div className="empty-editorial">
                    <div className="empty-editorial__title">Hali boshlanmagan</div>
                    <p>Biror filmni tomosha qilishni boshlang — u shu yerda davom ettiriladi.</p>
                    <Link to="/" className="empty-editorial__btn">
                        Barcha filmlar
                    </Link>
                </div>
            ) : (
                <div className="poster-grid">
                    {resume.map((r) => {
                        const p = percent(r)
                        return (
                            <div className="resume-card" key={r.id}>
                                <PosterCard item={toCatalogItem(r)} />
                                {p > 0 && (
                                    <div className="resume-bar" title={`${p}% ko‘rilgan`} aria-hidden="true">
                                        <i style={{ width: `${p}%` }} />
                                    </div>
                                )}
                            </div>
                        )
                    })}
                </div>
            )}
        </div>
    )
}
