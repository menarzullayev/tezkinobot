import { useMemo } from 'react'
import { Link } from 'react-router-dom'
import type { CatalogDetail, CatalogEpisode } from '../lib/api'
import { isNotFound } from '../lib/api'
import { contentTypeLabel, formatViews, metaLine } from '../lib/format'
import PosterPlaceholder from './PosterPlaceholder'
import Rating from './Rating'
import { StateView } from './StateViews'

interface DetailViewProps {
    data: CatalogDetail | undefined
    isPending: boolean
    isError: boolean
    error: unknown
}

function DetailSkeleton() {
    return (
        <div className="detail__top" aria-hidden="true">
            <div className="detail__poster">
                <div className="skeleton skeleton--poster" />
            </div>
            <div>
                <div className="skeleton skeleton--line" style={{ width: 90, height: 10 }} />
                <div className="skeleton skeleton--line" style={{ width: '70%', height: 34, marginTop: 12 }} />
                <div className="skeleton skeleton--line" style={{ width: '40%', marginTop: 18 }} />
                <div className="skeleton skeleton--line" style={{ marginTop: 22 }} />
                <div className="skeleton skeleton--line" />
                <div className="skeleton skeleton--line short" />
            </div>
        </div>
    )
}

/** Group episodes by season, seasons and episodes both ascending. */
function groupBySeason(episodes: CatalogEpisode[]): Array<[number, CatalogEpisode[]]> {
    const bySeason = new Map<number, CatalogEpisode[]>()
    for (const ep of episodes) {
        const list = bySeason.get(ep.season_number) ?? []
        list.push(ep)
        bySeason.set(ep.season_number, list)
    }
    return [...bySeason.entries()]
        .sort((a, b) => a[0] - b[0])
        .map(([season, eps]) => [season, eps.sort((a, b) => a.episode_number - b.episode_number)] as [number, CatalogEpisode[]])
}

/** Renders a catalog title's detail: poster, meta, description, episodes. */
export default function DetailView({ data, isPending, isError, error }: DetailViewProps) {
    const seasons = useMemo(() => (data ? groupBySeason(data.episodes) : []), [data])

    if (isPending) {
        return (
            <div className="container detail">
                <DetailSkeleton />
            </div>
        )
    }

    if (isError || !data) {
        const notFound = isNotFound(error)
        return (
            <div className="container detail">
                <Link to="/" className="back-link">
                    ← Katalogga qaytish
                </Link>
                <StateView
                    emoji={notFound ? '🔍' : '😕'}
                    title={notFound ? 'Kontent topilmadi' : 'Yuklashda xatolik'}
                    message={
                        notFound
                            ? "Bunday film yoki kod mavjud emas. Katalogdan tanlab ko'ring."
                            : "Ma'lumotni yuklab bo'lmadi. Birozdan so'ng qayta urinib ko'ring."
                    }
                    action={
                        <Link to="/" className="btn btn--ghost">
                            Bosh sahifa
                        </Link>
                    }
                />
            </div>
        )
    }

    const isEpisodic = data.content_type === 'series' || data.content_type === 'cartoon'
    const meta = metaLine([data.release_year, data.genre, data.country])

    return (
        <div className="container detail">
            <Link to="/" className="back-link">
                ← Katalogga qaytish
            </Link>

            <div className="detail__top">
                <div className="detail__poster">
                    <PosterPlaceholder title={data.title} seed={data.id} contentType={data.content_type} />
                </div>

                <div>
                    <div className="detail__type">{contentTypeLabel(data.content_type)}</div>
                    <h1 className="detail__title">{data.title}</h1>

                    <div className="detail__meta">
                        {meta && <span>{meta}</span>}
                        {meta && <span className="dot">·</span>}
                        <Rating value={data.rating} />
                        <span className="dot">·</span>
                        <span>{formatViews(data.views_count)} ko'rildi</span>
                    </div>

                    <div className="meta-tags">
                        <span className="tag">Til: {data.language}</span>
                        <span className="tag">Kod: {data.custom_code ?? data.numeric_id}</span>
                        {isEpisodic && data.episodes.length > 0 && (
                            <span className="tag">{data.episodes.length} qism</span>
                        )}
                    </div>

                    {data.description && <p className="detail__desc">{data.description}</p>}

                    <div className="detail__actions">
                        <button className="btn btn--primary" disabled title="Tez orada">
                            ▶ Tomosha qilish
                        </button>
                        <span className="detail__hint">Tomosha bot orqali — tez orada shu yerda.</span>
                    </div>
                </div>
            </div>

            {isEpisodic && seasons.length > 0 && (
                <section className="episodes">
                    <h2>Qismlar</h2>
                    {seasons.map(([season, eps]) => (
                        <div className="season" key={season}>
                            <div className="season__label">{season}-fasl</div>
                            <div className="episode-list">
                                {eps.map((ep) => (
                                    <div className="episode" key={ep.id}>
                                        <span className="episode__num">{ep.episode_number}</span>
                                        <span className="episode__title">
                                            {ep.title || `${ep.episode_number}-qism`}
                                        </span>
                                        <span className="episode__type">{ep.file_type}</span>
                                    </div>
                                ))}
                            </div>
                        </div>
                    ))}
                </section>
            )}
        </div>
    )
}
