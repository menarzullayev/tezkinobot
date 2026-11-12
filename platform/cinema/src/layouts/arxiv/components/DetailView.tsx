import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { showBackButton } from '../../../lib/telegram'
import type { CatalogDetail, CatalogEpisode } from '../../../lib/api'
import { isNotFound } from '../../../lib/api'
import { formatRating, splitBilingual } from '../../../lib/format'
import { altTitle, cleanTitle, filmCode, hasRating, parseDossier } from '../lib/dossier'
import { isRealGenre } from '../lib/taxonomy'
import { recordProgress } from '../../../lib/resume'
import DownloadList from './DownloadList'
import EpisodeList from './EpisodeList'
import RecordPanel from './RecordPanel'
import ReportButton from './ReportButton'
import SimilarStrip from './SimilarRail'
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

/** A section head: mono label, then a hairline running to the margin. */
export function SectionHead({ title, aside }: { title: string; aside?: ReactNode }) {
    return (
        <div className="sec__head">
            <h2 className="sec__title">{title}</h2>
            <span className="sec__rule" aria-hidden="true" />
            {aside}
        </div>
    )
}

/** Sticky bar: back to results, then the accession number on the right. */
function DossierBar({ code }: { code?: string }) {
    const navigate = useNavigate()
    const goBack = () => {
        if (window.history.length > 1) navigate(-1)
        else navigate('/')
    }
    // Wire Telegram's native BackButton to the same action while mounted (no-op in a browser).
    useEffect(() => showBackButton(goBack), []) // eslint-disable-line react-hooks/exhaustive-deps

    return (
        <header className="dossier__bar">
            <button type="button" className="dossier__back" onClick={goBack}>
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M15 5l-7 7 7 7" />
                </svg>
                Natijalarga qaytish
            </button>
            <span className="dossier__spacer" />
            {code && (
                <span className="dossier__accession">
                    kod <b>{code}</b>
                </span>
            )}
        </header>
    )
}

function Screen({ code, children }: { code?: string; children: ReactNode }) {
    return (
        <div className="dossier">
            <DossierBar code={code} />
            {children}
        </div>
    )
}

function DossierSkeleton() {
    return (
        <div className="dossier__body" aria-hidden="true">
            <div className="record">
                <div className="skel skel--poster" />
            </div>
            <div className="reading">
                <div className="skel" style={{ height: 30, width: '58%' }} />
                <div className="skel" style={{ height: 14, width: '32%', marginTop: 12 }} />
                <div className="skel" style={{ aspectRatio: '16 / 9', marginTop: 26 }} />
            </div>
        </div>
    )
}

/** The synopsis, with its language tabs when the source carries both halves. */
function Synopsis({ text }: { text: string }) {
    const halves = splitBilingual(text)
    const hasBoth = Boolean(halves.uz && halves.ru)
    const prefRu = (() => {
        try {
            return localStorage.getItem('tezkino.lang') === 'ru'
        } catch {
            return false
        }
    })()
    const [lang, setLang] = useState<'uz' | 'ru'>(prefRu && halves.ru ? 'ru' : 'uz')
    const body = lang === 'ru' && halves.ru ? halves.ru : halves.uz ?? halves.ru
    if (!body) return null

    return (
        <section className="sec">
            <SectionHead
                title="Annotatsiya"
                aside={
                    hasBoth ? (
                        <div className="syn__tabs" role="tablist" aria-label="Annotatsiya tili">
                            <button
                                type="button"
                                role="tab"
                                aria-selected={lang === 'uz'}
                                className={`syn__tab${lang === 'uz' ? ' is-active' : ''}`}
                                onClick={() => setLang('uz')}
                            >
                                O'zbekcha
                            </button>
                            <button
                                type="button"
                                role="tab"
                                aria-selected={lang === 'ru'}
                                className={`syn__tab${lang === 'ru' ? ' is-active' : ''}`}
                                onClick={() => setLang('ru')}
                            >
                                Ruscha
                            </button>
                        </div>
                    ) : undefined
                }
            />
            <p className="syn">{body}</p>
        </section>
    )
}

/**
 * The title screen as a dossier.
 *
 * Two columns: the catalogue record on the left (poster, actions, facts), the
 * reading on the right (heading, player, annotation, parts, downloads). The
 * player sits inside the page rather than taking it over, so leaving it returns
 * the reader to their filters and their place in the grid.
 */
export default function DetailView({ data, isPending, isError, error }: DetailViewProps) {
    const seasons = useMemo(() => (data ? groupBySeason(data.episodes) : []), [data])
    const record = useMemo(() => parseDossier(data?.description), [data?.description])
    const playerRef = useRef<WatchPlayerHandle>(null)
    const playerSectionRef = useRef<HTMLDivElement>(null)
    const downloadsRef = useRef<HTMLDivElement>(null)

    if (isPending) {
        return (
            <Screen>
                <DossierSkeleton />
            </Screen>
        )
    }

    if (isError || !data) {
        const notFound = isNotFound(error)
        return (
            <Screen>
                <div className="state">
                    <p className="state__mark">{notFound ? 'topilmadi' : 'xatolik'}</p>
                    <h1 className="state__title">{notFound ? 'Bunday yozuv yo‘q' : 'Yuklashda xatolik'}</h1>
                    <p className="state__text">
                        {notFound
                            ? 'Bu kod yoki havola arxivda mavjud emas. Katalogdan qidirib ko‘ring.'
                            : "Ma'lumotni yuklab bo‘lmadi. Birozdan so‘ng qayta urinib ko‘ring."}
                    </p>
                    <div className="state__action">
                        <a className="btn btn--primary" href="/">
                            Katalogga qaytish
                        </a>
                    </div>
                </div>
            </Screen>
        )
    }

    const isEpisodic = data.content_type === 'series' || data.content_type === 'cartoon'
    const hasDownloads = data.media_files.length > 0
    const rated = hasRating(data.rating)
    const title = cleanTitle(data.title)
    const alt = altTitle(record.origTitle, title)

    const handleWatch = () => {
        playerSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
        // Funnels through the SAME gated ticket request as the player's own play button.
        playerRef.current?.play()
    }
    const handleDownload = () => downloadsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })

    return (
        <Screen code={filmCode(data)}>
            <div className="dossier__body">
                <RecordPanel
                    data={data}
                    record={record}
                    onWatch={handleWatch}
                    onDownload={handleDownload}
                    hasDownloads={hasDownloads}
                />

                <main className="reading">
                    <h1 className="reading__title">{title}</h1>
                    {alt && <p className="reading__orig">{alt}</p>}
                    <p className="reading__line">
                        {data.release_year != null && <span>{data.release_year}</span>}
                        {isRealGenre(data.genre) && <span>{data.genre}</span>}
                        {rated && <b>★ {formatRating(data.rating)}</b>}
                    </p>

                    <section className="sec" ref={playerSectionRef}>
                        <SectionHead title="Tomosha" />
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

                    {record.synopsis && <Synopsis text={record.synopsis} />}

                    {isEpisodic && seasons.length > 0 && <EpisodeList seasons={seasons} onPlay={handleWatch} />}

                    <div ref={downloadsRef} style={{ scrollMarginTop: 68 }}>
                        <DownloadList files={data.media_files} startCode={filmCode(data)} />
                    </div>

                    {isRealGenre(data.genre) && <SimilarStrip data={data} />}

                    <div className="report">
                        <ReportButton numericId={data.numeric_id} />
                    </div>
                </main>
            </div>
        </Screen>
    )
}
