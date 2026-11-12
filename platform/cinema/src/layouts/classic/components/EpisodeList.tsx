import { useState } from 'react'
import type { CatalogEpisode } from '../../../lib/api'

interface EpisodeListProps {
    /** Seasons grouped ascending (season number → episodes), from DetailView. */
    seasons: Array<[number, CatalogEpisode[]]>
    /**
     * Open the title stream. The public catalog has no per-episode watch id yet, so every
     * episode play affordance funnels through the single title-level gated player.
     */
    onPlay: () => void
}

const PlayGlyph = () => (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
        <path d="M8 5.14v13.72L19 12z" />
    </svg>
)

/** "Qismlar" — season tabs over a dark episode list; each row opens the title stream. */
export default function EpisodeList({ seasons, onPlay }: EpisodeListProps) {
    const [active, setActive] = useState(0)
    if (seasons.length === 0) return null

    const safeIndex = active < seasons.length ? active : 0
    const [, episodes] = seasons[safeIndex]!

    return (
        <section className="tsection eps">
            <div className="tsection__head">
                <h2 className="tsection__title">Qismlar</h2>
                {seasons.length > 1 && (
                    <div className="eps__seasons">
                        {seasons.map(([season], i) => (
                            <button
                                key={season}
                                type="button"
                                className={`season-tab${i === safeIndex ? ' season-tab--active' : ''}`}
                                onClick={() => setActive(i)}
                            >
                                {season}-fasl
                            </button>
                        ))}
                    </div>
                )}
            </div>

            <div className="ep-list">
                {episodes.map((ep) => (
                    <button key={ep.id} type="button" className="ep-row" onClick={onPlay}>
                        <span className="ep-row__num">{ep.episode_number}</span>
                        <span className="ep-row__body">
                            <span className="ep-row__title">{ep.title || `${ep.episode_number}-qism`}</span>
                            <span className="ep-row__type">{ep.file_type}</span>
                        </span>
                        <span className="ep-row__play" aria-hidden="true">
                            <PlayGlyph />
                        </span>
                    </button>
                ))}
            </div>
        </section>
    )
}
