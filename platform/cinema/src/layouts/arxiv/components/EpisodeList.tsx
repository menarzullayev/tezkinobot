import { useState } from 'react'
import type { CatalogEpisode } from '../../../lib/api'
import { SectionHead } from './DetailView'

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
    <svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
        <path d="M8 5.14v13.72L19 12z" />
    </svg>
)

/** "Qismlar" — a numbered register of episodes; each row opens the title stream. */
export default function EpisodeList({ seasons, onPlay }: EpisodeListProps) {
    const [active, setActive] = useState(0)
    if (seasons.length === 0) return null

    const safeIndex = active < seasons.length ? active : 0
    const [, episodes] = seasons[safeIndex]!

    return (
        <section className="sec">
            <SectionHead
                title="Qismlar"
                aside={
                    seasons.length > 1 ? (
                        <div className="seasons" role="group" aria-label="Fasllar">
                            {seasons.map(([season], i) => (
                                <button
                                    key={season}
                                    type="button"
                                    className={`season${i === safeIndex ? ' is-active' : ''}`}
                                    aria-pressed={i === safeIndex}
                                    onClick={() => setActive(i)}
                                >
                                    {season}-fasl
                                </button>
                            ))}
                        </div>
                    ) : undefined
                }
            />
            <div className="rows">
                {episodes.map((ep) => (
                    <button key={ep.id} type="button" className="row" onClick={onPlay}>
                        <span className="row__n">{String(ep.episode_number).padStart(2, '0')}</span>
                        <span className="row__body">
                            <span className="row__title">{ep.title || `${ep.episode_number}-qism`}</span>
                        </span>
                        <span className="row__right" aria-hidden="true">
                            <PlayGlyph />
                        </span>
                    </button>
                ))}
            </div>
        </section>
    )
}
