import { Link } from 'react-router-dom'
import type { CatalogItem } from '../../../lib/api'
import { useResumeList, type ResumeItem } from '../../../lib/resume'
import TicketRow from '../components/TicketRow'
import { StateView } from '../components/StateViews'

/** Rebuild a CatalogItem good enough for a ticket row from the stored resume snapshot. */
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

/** /continue — "Davom ettirish", backed by client-side watch progress. Each row resumes its title. */
export default function ContinuePage() {
    const resume = useResumeList()

    return (
        <div className="col">
            <section className="board">
                <div className="board__head">
                    <h1 className="board__title">Davom ettirish</h1>
                    {resume.length > 0 && <span className="board__count">{resume.length} ta</span>}
                </div>

                {resume.length === 0 ? (
                    <StateView
                        title="Hali boshlanmagan"
                        message="Biror filmni tomosha qilishni boshlang — u shu yerda davom ettiriladi."
                        action={
                            <Link to="/" className="btn btn--primary">
                                Katalogga o‘tish
                            </Link>
                        }
                    />
                ) : (
                    <div className="board__rows">
                        {resume.map((r) => (
                            <TicketRow key={r.id} item={toCatalogItem(r)} progress={percent(r)} />
                        ))}
                    </div>
                )}
            </section>
        </div>
    )
}
