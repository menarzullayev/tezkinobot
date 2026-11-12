import { Link } from 'react-router-dom'
import type { CatalogItem } from '../../../lib/api'
import { useResumeList, type ResumeItem } from '../../../lib/resume'
import ArchiveGrid from '../components/ArchiveGrid'
import { StateView } from '../components/StateViews'

/** Rebuild a CatalogItem good enough for the card from the stored resume snapshot. */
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
 * /continue — "Davom ettirish". Backed by client-side watch progress
 * (localStorage); the inline player records position and each card resumes at
 * the same title.
 */
export default function ContinuePage() {
    const resume = useResumeList()
    const progressById = Object.fromEntries(resume.map((r) => [r.id, percent(r)]))

    return (
        <div className="page" id="natijalar">
            <div className="page__head">
                <h1 className="page__title">Davom ettirish</h1>
                {resume.length > 0 && <span className="page__count">{resume.length} ta</span>}
            </div>

            {resume.length === 0 ? (
                <StateView
                    mark="hali boshlanmagan"
                    title="Ochilgan film yo‘q"
                    text="Biror filmni tomosha qilishni boshlang — u shu yerda davom etadi."
                    action={
                        <Link to="/" className="btn btn--primary">
                            Katalogga qaytish
                        </Link>
                    }
                />
            ) : (
                <ArchiveGrid
                    items={resume.map(toCatalogItem)}
                    hasMore={false}
                    loadingMore={false}
                    onMore={() => {}}
                    progressById={progressById}
                />
            )}
        </div>
    )
}
