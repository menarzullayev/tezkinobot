import { useEffect, useMemo, useRef, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { showBackButton } from '../../../lib/telegram'
import type { CatalogDetail, CatalogEpisode } from '../../../lib/api'
import { isNotFound } from '../../../lib/api'
import { filmCode, groupCode } from '../lib/code'
import { recordProgress } from '../../../lib/resume'
import DownloadList from './DownloadList'
import EpisodeList from './EpisodeList'
import ReportButton from './ReportButton'
import SimilarBoard from './SimilarBoard'
import TitleTicket from './TitleTicket'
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

/**
 * Sticky fascia for the title screen. The code stays stamped in the header for the whole visit —
 * on this concept it is the thing being watched, not a metadata footnote, so it never scrolls away.
 */
function TicketHead({ code }: { code: number | null }) {
    const navigate = useNavigate()
    const goBack = () => {
        if (window.history.length > 1) navigate(-1)
        else navigate('/')
    }
    // Wire Telegram's native BackButton to the same action while this screen is mounted.
    useEffect(() => showBackButton(goBack), []) // eslint-disable-line react-hooks/exhaustive-deps

    return (
        <header className="fascia fascia--screen">
            <div className="fascia__inner">
                <button type="button" className="fascia__back" onClick={goBack}>
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                        <path d="M15 5l-7 7 7 7" />
                    </svg>
                    Orqaga
                </button>
                <Link to="/" className="fascia__brand">
                    <span className="fascia__mark">TEZKINO</span>
                </Link>
                {code != null ? (
                    <span className="stamp">
                        <span className="stamp__k">Kod</span>
                        <span className="stamp__v">{groupCode(code)}</span>
                    </span>
                ) : (
                    <span className="fascia__sub">bilet</span>
                )}
            </div>
        </header>
    )
}

function Screen({ code, children }: { code: number | null; children: ReactNode }) {
    return (
        <div className="screen">
            <TicketHead code={code} />
            {children}
        </div>
    )
}

function TicketSkeleton() {
    return (
        <div className="screen__body" aria-hidden="true">
            <div className="tk tk--skel">
                <div className="tk__stub">
                    <div className="tk__codewrap">
                        <div className="skel skel--label" />
                        <div className="skel skel--code" />
                    </div>
                    <div className="skel tk__plate" />
                </div>
                <div className="tk__perf" />
                <div className="tk__body">
                    <div className="skel skel--line" style={{ width: '52%', height: 26 }} />
                    <div className="skel skel--line" style={{ width: '34%', marginTop: 14 }} />
                    <div className="skel skel--line" style={{ marginTop: 22 }} />
                    <div className="skel skel--line short" />
                </div>
            </div>
        </div>
    )
}

/** The title screen: the ticket, then the screening, then everything the ticket entitles you to. */
export default function DetailView({ data, isPending, isError, error }: DetailViewProps) {
    const seasons = useMemo(() => (data ? groupBySeason(data.episodes) : []), [data])
    const playerRef = useRef<WatchPlayerHandle>(null)
    const playerSectionRef = useRef<HTMLDivElement>(null)
    const downloadsRef = useRef<HTMLDivElement>(null)

    if (isPending) {
        return (
            <Screen code={null}>
                <TicketSkeleton />
            </Screen>
        )
    }

    if (isError || !data) {
        const notFound = isNotFound(error)
        return (
            <Screen code={null}>
                <div className="screen__body">
                    <div className="state state--screen">
                        <p className="state__title">{notFound ? 'Bunday kod yo‘q' : 'Yuklashda xatolik'}</p>
                        <p className="state__text">
                            {notFound
                                ? 'Bu kod bo‘yicha film topilmadi. Raqamni tekshirib, qaytadan kiriting.'
                                : 'Ma’lumotni yuklab bo‘lmadi. Birozdan so‘ng qayta urinib ko‘ring.'}
                        </p>
                        <Link to="/" className="btn btn--primary">
                            Kod kiritish
                        </Link>
                    </div>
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
        <Screen code={filmCode(data)}>
            <div className="screen__body">
                <TitleTicket
                    data={data}
                    onWatch={handleWatch}
                    onDownload={handleDownload}
                    hasDownloads={hasDownloads}
                />

                <section className="sect" ref={playerSectionRef}>
                    <div className="sect__head">
                        <h2 className="sect__title">Seans</h2>
                    </div>
                    <WatchPlayer
                        ref={playerRef}
                        titleId={data.id}
                        watchId={data.watch_id ?? null}
                        isWatchable={Boolean(data.is_watchable)}
                        posterUrl={data.poster_url ?? null}
                        availableQualities={data.available_qualities}
                        forceHls={data.watch_id === 'live-zortv' || data.custom_code === 'live-zortv'}
                        onProgress={(pos, dur) => recordProgress(data, pos, dur, Date.now())}
                    />
                </section>

                {isEpisodic && seasons.length > 0 && <EpisodeList seasons={seasons} onPlay={handleWatch} />}

                <div ref={downloadsRef} style={{ scrollMarginTop: 72 }}>
                    <DownloadList files={data.media_files} startCode={filmCode(data)} />
                </div>

                {data.genre && <SimilarBoard data={data} />}

                <div className="screen__report">
                    <ReportButton numericId={data.numeric_id} />
                </div>
            </div>
        </Screen>
    )
}
