import { Link } from 'react-router-dom'
import type { CatalogItem } from '../../../lib/api'
import { useResumeList, type ResumeItem } from '../../../lib/resume'
import PosterCard from '../components/PosterCard'
import { StateView } from '../components/StateViews'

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
 * the inline player records position, and each card resumes at the same title. The
 * progress bar rides on the poster itself rather than under it — same card, one extra fact.
 */
export default function ContinuePage() {
    const resume = useResumeList()

    if (resume.length === 0) {
        return (
            <div className="results">
                <StateView
                    emoji="🎬"
                    title="Hali boshlanmagan"
                    message="Biror filmni tomosha qilishni boshlang — u shu yerda davom ettiriladi."
                    action={
                        <Link to="/" className="btn btn--ghost">
                            Barcha filmlar
                        </Link>
                    }
                />
            </div>
        )
    }

    return (
        <div className="results">
            <div className="results__head">
                <h1 className="results__title">Davom ettirish</h1>
                <div className="results__right">
                    <span className="results__count">{resume.length} ta</span>
                </div>
            </div>
            <div className="pgrid">
                {resume.map((r) => (
                    <PosterCard key={r.id} item={toCatalogItem(r)} progress={percent(r)} />
                ))}
            </div>
        </div>
    )
}
