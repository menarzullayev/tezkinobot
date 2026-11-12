import { useState } from 'react'
import type { CatalogDetail } from '../../../lib/api'
import { contentTypeLabel, formatRating, formatViews, languageLabel } from '../../../lib/format'
import { filmCode, hasRating, realQualities, type DossierRecord } from '../lib/dossier'
import { isRealGenre } from '../lib/taxonomy'
import { toneForSeed } from '../lib/tone'
import { toggleFavorite, useIsFavorite } from '../../../lib/favorites'
import { hapticImpact } from '../../../lib/telegram'

interface RecordPanelProps {
    data: CatalogDetail
    /** Parsed description fields (director, cast, status…). */
    record: DossierRecord
    /** Start playback through the gated ticket request. */
    onWatch: () => void
    /** Jump to the download list. */
    onDownload: () => void
    hasDownloads: boolean
}

const PlayIcon = () => (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
        <path d="M8 5.14v13.72L19 12z" />
    </svg>
)
const BookmarkIcon = ({ filled }: { filled: boolean }) => (
    <svg width="14" height="14" viewBox="0 0 24 24" fill={filled ? 'currentColor' : 'none'} stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M6 4h12v16l-6-4-6 4z" />
    </svg>
)
const ShareIcon = () => (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <circle cx="6" cy="12" r="2.2" />
        <circle cx="17.5" cy="6" r="2.2" />
        <circle cx="17.5" cy="18" r="2.2" />
        <path d="M8 11 15.5 7M8 13l7.5 4" />
    </svg>
)

interface Fact {
    k: string
    v: string
    mono?: boolean
}

/** Build the catalogue record — only rows the data actually carries. */
function buildFacts(data: CatalogDetail, record: DossierRecord): Fact[] {
    const rows: Fact[] = []
    rows.push({ k: 'Kod', v: filmCode(data), mono: true })
    rows.push({ k: 'Tur', v: contentTypeLabel(data.content_type) })
    if (isRealGenre(data.genre)) rows.push({ k: 'Janr', v: data.genre })
    if (data.release_year != null) rows.push({ k: 'Yil', v: String(data.release_year), mono: true })
    if (data.country) rows.push({ k: 'Mamlakat', v: data.country })
    if (record.director) rows.push({ k: 'Rejissyor', v: record.director })
    if (record.actors.length > 0) rows.push({ k: 'Aktyorlar', v: record.actors.slice(0, 8).join(', ') })
    if (data.episodes.length > 0) {
        rows.push({ k: 'Qismlar', v: String(data.episodes.length), mono: true })
    } else if (record.status) {
        rows.push({ k: 'Holat', v: record.status })
    }
    rows.push({ k: 'Ovoz', v: languageLabel(data.language) })
    const qualities = realQualities(data.available_qualities)
    if (qualities.length > 0) rows.push({ k: 'Sifat', v: qualities.join(' · '), mono: true })
    if (hasRating(data.rating)) rows.push({ k: 'Reyting', v: `★ ${formatRating(data.rating)}`, mono: true })
    rows.push({ k: "Ko'rish", v: formatViews(data.views_count), mono: true })
    return rows
}

/**
 * The left column of the dossier: the poster, the actions, and the catalogue
 * record itself — a definition list on hairlines, keys in mono small caps and
 * values right where a reference work would put them.
 */
export default function RecordPanel({ data, record, onWatch, onDownload, hasDownloads }: RecordPanelProps) {
    const fav = useIsFavorite(data.id)
    const [copied, setCopied] = useState(false)
    const [imgBroken, setImgBroken] = useState(false)
    const posterUrl = imgBroken ? null : data.poster_url ?? null
    const facts = buildFacts(data, record)

    const onShare = async () => {
        hapticImpact('light')
        const url = window.location.href
        try {
            if (navigator.share) {
                await navigator.share({ title: data.title, url })
                return
            }
            await navigator.clipboard.writeText(url)
            setCopied(true)
            window.setTimeout(() => setCopied(false), 1600)
        } catch {
            // Share sheet cancelled, or the clipboard was blocked — nothing to do.
        }
    }

    return (
        <aside className="record" aria-label="Katalog yozuvi">
            <div className="record__poster" style={posterUrl ? undefined : { background: toneForSeed(data.id) }}>
                {posterUrl && <img src={posterUrl} alt="" onError={() => setImgBroken(true)} />}
            </div>

            <div className="record__actions">
                <button type="button" className="btn btn--primary btn--block" onClick={onWatch}>
                    <PlayIcon />
                    Tomosha qilish
                </button>
                <div className="record__row">
                    <button
                        type="button"
                        className={`btn${fav ? ' btn--on' : ''}`}
                        aria-pressed={fav}
                        onClick={() => {
                            hapticImpact('light')
                            toggleFavorite(data)
                        }}
                    >
                        <BookmarkIcon filled={fav} />
                        {fav ? 'Saqlangan' : 'Saqlash'}
                    </button>
                    <button type="button" className="btn" onClick={onShare}>
                        <ShareIcon />
                        {copied ? 'Nusxalandi' : 'Ulashish'}
                    </button>
                </div>
                {hasDownloads && (
                    <button type="button" className="btn btn--block" onClick={onDownload}>
                        Yuklab olish
                    </button>
                )}
            </div>

            <dl className="facts">
                <p className="facts__caption">Yozuv</p>
                {facts.map((f) => (
                    <div className="facts__row" key={f.k}>
                        <dt className="facts__k">{f.k}</dt>
                        <dd className={`facts__v${f.mono ? ' facts__v--mono' : ''}`}>{f.v}</dd>
                    </div>
                ))}
            </dl>
        </aside>
    )
}
