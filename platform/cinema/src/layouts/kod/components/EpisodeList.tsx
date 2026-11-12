import { useState } from 'react'
import type { CatalogEpisode } from '../../../lib/api'

interface EpisodeListProps {
    /** Seasons grouped ascending (season number → episodes), from DetailView. */
    seasons: Array<[number, CatalogEpisode[]]>
    /**
     * Open the title stream. The public catalog has no per-episode watch id yet, so every episode
     * play affordance funnels through the single title-level gated player.
     */
    onPlay: () => void
}

/** "Qismlar" — a numbered manifest under the ticket. Each row opens the same gated stream. */
export default function EpisodeList({ seasons, onPlay }: EpisodeListProps) {
    const [active, setActive] = useState(0)
    if (seasons.length === 0) return null

    const safeIndex = active < seasons.length ? active : 0
    const [, episodes] = seasons[safeIndex]!

    return (
        <section className="sect">
            <div className="sect__head">
                <h2 className="sect__title">Qismlar</h2>
                {seasons.length > 1 && (
                    <div className="seasons" role="group" aria-label="Fasl">
                        {seasons.map(([season], i) => (
                            <button
                                key={season}
                                type="button"
                                className={`qtab${i === safeIndex ? ' is-on' : ''}`}
                                aria-pressed={i === safeIndex}
                                onClick={() => setActive(i)}
                            >
                                {season}-fasl
                            </button>
                        ))}
                    </div>
                )}
            </div>

            <div className="eps">
                {episodes.map((ep) => (
                    <button key={ep.id} type="button" className="ep" onClick={onPlay}>
                        <span className="ep__num">{String(ep.episode_number).padStart(2, '0')}</span>
                        <span className="ep__title">{ep.title || `${ep.episode_number}-qism`}</span>
                        <span className="ep__type">{ep.file_type}</span>
                        <span className="ep__go" aria-hidden="true">
                            ▸
                        </span>
                    </button>
                ))}
            </div>
        </section>
    )
}
