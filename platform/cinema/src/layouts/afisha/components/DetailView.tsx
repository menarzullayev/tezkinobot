import { useEffect, useMemo, useRef, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { showBackButton } from '../../../lib/telegram'
import type { CatalogDetail, CatalogEpisode } from '../../../lib/api'
import { isNotFound } from '../../../lib/api'
import { formatRating, formatViews, languageLabel } from '../../../lib/format'
import { recordProgress } from '../../../lib/resume'
import { toneForSeed } from '../lib/tone'
import { cleanGenre } from '../lib/titleText'
import DownloadList from './DownloadList'
import EpisodeList from './EpisodeList'
import ReportButton from './ReportButton'
import SimilarRail from './SimilarRail'
import TitleHero from './TitleHero'
import WatchPlayer, { type WatchPlayerHandle } from './WatchPlayer'

interface DetailViewProps {
    data: CatalogDetail | undefined
    isPending: boolean
    isError: boolean
    error: unknown
}

/** Group episodes by season, seasons and episodes both ascending. */
export function groupBySeason(episodes: CatalogEpisode[]): Array<[number, CatalogEpisode[]]> {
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

/** Back + dub label, floating over the backdrop. No wordmark — the poster is the header. */
function TitleBar() {
    const navigate = useNavigate()
    const goBack = () => {
        if (window.history.length > 1) navigate(-1)
        else navigate('/')
    }
    // Wire Telegram's native BackButton to the same back action while this screen is mounted (no-op in a browser).
    useEffect(() => showBackButton(goBack), []) // eslint-disable-line react-hooks/exhaustive-deps
    return (
        <div className="tbar">
            <button type="button" className="tbar__back" onClick={goBack}>
                <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M15 5l-7 7 7 7" />
                </svg>
                Orqaga
            </button>
            <span className="tbar__dub">O'zbek dublyaj</span>
        </div>
    )
}

function Screen({ children }: { children: ReactNode }) {
    return (
        <div className="tscreen">
            <TitleBar />
            {children}
        </div>
    )
}

function TitleSkeleton() {
    return (
        <div className="thero" aria-hidden="true">
            <div className="thero__media" />
            <div className="thero__inner">
                <div className="skeleton" style={{ width: 'min(520px, 80%)', height: 56 }} />
                <div className="skeleton" style={{ width: 220, height: 14, marginTop: 18 }} />
                <div className="skeleton" style={{ width: 130, height: 36, marginTop: 22 }} />
            </div>
        </div>
    )
}

/** Facts — a hairline strip, only rows backed by real data (no runtime / subtitle fabrication). */
function Facts({ data }: { data: CatalogDetail }) {
    const props = (data.properties ?? {}) as Record<string, unknown>
    const rows: Array<[string, string]> = []
    const genre = cleanGenre(data.genre)
    if (genre) rows.push(['Janr', genre])
    const genresRu = Array.isArray(props.genres_ru) ? (props.genres_ru as string[]).filter(Boolean).join(', ') : ''
    if (genresRu) rows.push(['Janr (asl)', genresRu])
    if (typeof props.director === 'string' && props.director) rows.push(['Rejissyor', props.director])
    const actors = Array.isArray(props.actors) ? (props.actors as string[]).filter(Boolean).slice(0, 12).join(', ') : ''
    if (actors) rows.push(['Aktyorlar', actors])
    if (typeof props.duration_text === 'string' && props.duration_text) rows.push(['Davomiyligi', props.duration_text])
    if (typeof props.episode_badge === 'string' && props.episode_badge) rows.push(['Holat', props.episode_badge])
    if (data.country) rows.push(['Mamlakat', data.country])
    if (data.release_year != null) rows.push(['Yil', String(data.release_year)])
    rows.push(['Ovoz', languageLabel(data.language)])
    const likes = typeof props.likes === 'number' ? props.likes : null
    const dislikes = typeof props.dislikes === 'number' ? props.dislikes : null
    if (likes != null || dislikes != null) rows.push(['Baholar', `+${likes ?? 0} / −${dislikes ?? 0}`])
    rows.push(["Ko'rishlar", `${formatViews(data.views_count)} marta`])
    if (data.rating !== null && !Number.isNaN(data.rating)) rows.push(['Reyting', `★ ${formatRating(data.rating)}`])

    return (
        <div className="tfacts">
            {rows.map(([k, v]) => (
                <div className="tfacts__row" key={k}>
                    <span className="tfacts__k">{k}</span>
                    <span className="tfacts__v">{v}</span>
                </div>
            ))}
        </div>
    )
}

/**
 * The title screen: backdrop hero, then the player full-bleed, then the details.
 *
 * The player is not boxed into a two-column layout beside a facts card any more — it
 * spans the page at 16:9, because a film screen inside a sidebar is a preview, not a
 * cinema. The facts drop below it as a hairline strip where they can be read without
 * competing for the frame.
 */
export default function DetailView({ data, isPending, isError, error }: DetailViewProps) {
    const seasons = useMemo(() => (data ? groupBySeason(data.episodes) : []), [data])
    const playerRef = useRef<WatchPlayerHandle>(null)
    const playerSectionRef = useRef<HTMLDivElement>(null)
    const downloadsRef = useRef<HTMLDivElement>(null)

    if (isPending) {
        return (
            <Screen>
                <TitleSkeleton />
            </Screen>
        )
    }

    if (isError || !data) {
        const notFound = isNotFound(error)
        return (
            <Screen>
                <div className="state">
                    <div className="state__emoji" aria-hidden="true">
                        {notFound ? '🔍' : '😕'}
                    </div>
                    <h2>{notFound ? 'Kontent topilmadi' : 'Yuklashda xatolik'}</h2>
                    <p>
                        {notFound
                            ? "Bunday film yoki kod mavjud emas. Katalogdan tanlab ko'ring."
                            : "Ma'lumotni yuklab bo'lmadi. Birozdan so'ng qayta urinib ko'ring."}
                    </p>
                    <button type="button" className="btn btn--primary" onClick={() => (window.location.href = '/')}>
                        Bosh sahifa
                    </button>
                </div>
            </Screen>
        )
    }

    const isEpisodic = data.content_type === 'series' || data.content_type === 'cartoon'
    const hasDownloads = data.media_files.length > 0

    const handleWatch = () => {
        playerSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
        // Funnels through the SAME gated ticket request as the player's own play button.
        playerRef.current?.play()
    }
    const handleDownload = () => {
        downloadsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }

    return (
        <Screen>
            <TitleHero data={data} onWatch={handleWatch} onDownload={handleDownload} hasDownloads={hasDownloads} />

            <section className="tsection" ref={playerSectionRef}>
                <div className="tsection__head">
                    <h2 className="eyebrow">Onlayn ko'rish</h2>
                </div>
                <WatchPlayer
                    ref={playerRef}
                    titleId={data.id}
                    watchId={data.watch_id ?? null}
                    isWatchable={Boolean(data.is_watchable)}
                    tone={toneForSeed(data.id)}
                    posterUrl={data.poster_url ?? null}
                    availableQualities={data.available_qualities}
                    forceHls={data.watch_id === 'live-zortv' || data.custom_code === 'live-zortv'}
                    onProgress={(pos, dur) => recordProgress(data, pos, dur, Date.now())}
                />
                <Facts data={data} />
            </section>

            {isEpisodic && seasons.length > 0 && <EpisodeList seasons={seasons} onPlay={handleWatch} />}

            {Array.isArray(data.properties?.screenshots) && (data.properties.screenshots as string[]).length > 0 && (
                <section className="tsection">
                    <div className="tsection__head">
                        <h2 className="eyebrow">Kadrlar</h2>
                    </div>
                    <div className="rail">
                        {(data.properties.screenshots as string[]).slice(0, 8).map((src) => (
                            <div key={src} className="rail__item">
                                <img className="tshot" src={src} alt="" loading="lazy" />
                            </div>
                        ))}
                    </div>
                </section>
            )}

            <div ref={downloadsRef} style={{ scrollMarginTop: 72 }}>
                <DownloadList files={data.media_files} startCode={data.direct_code ?? data.custom_code ?? data.numeric_id} />
            </div>

            {data.genre && <SimilarRail data={data} />}

            <div className="tscreen__report">
                <ReportButton numericId={data.numeric_id} />
            </div>
        </Screen>
    )
}
