import { useEffect, useState } from 'react'
import type { CatalogDetail } from '../../../lib/api'
import { filmCode, groupCode } from '../lib/code'
import { formatRating, formatViews, languageLabel, splitBilingual, splitDescription } from '../../../lib/format'
import { displayGenre } from '../lib/taxonomy'
import { toggleFavorite, useIsFavorite } from '../../../lib/favorites'
import { hapticImpact } from '../../../lib/telegram'

interface TitleTicketProps {
    data: CatalogDetail
    /** Start playback (scrolls to + triggers the gated inline player). */
    onWatch: () => void
    /** Jump to the download list (only meaningful when downloads exist). */
    onDownload: () => void
    /** Whether a "Yuklab olish" action should be offered (media files present). */
    hasDownloads: boolean
}

// The AsilMedia "Asl nom" is a keyword-stuffed SEO string, not a genuine alternate title, so the
// original-title line only renders when it reads like a clean short name. Keeps the slot honest.
const SEO_NOISE =
    /tarjima|skachat|tas-?ix|full\s*hd|uzbek\s+tilida|o['’ʼ]?zbekcha|premyera|treyler|\d{3,4}p|\bmp4\b|download|смотреть|онлайн/i
function isCleanOrig(s: string): boolean {
    return s.length <= 60 && !SEO_NOISE.test(s)
}

const HeartIcon = ({ filled }: { filled: boolean }) => (
    <svg
        width="16"
        height="16"
        viewBox="0 0 24 24"
        fill={filled ? 'currentColor' : 'none'}
        stroke="currentColor"
        strokeWidth="1.9"
        aria-hidden="true"
    >
        <path d="M12 21s-7-4.5-9.5-9C1 9 2.5 5.3 6 5.3c2 0 3.2 1.3 4 2.4.8-1.1 2-2.4 4-2.4 3.5 0 5 3.7 3.5 6.7C19 16.5 12 21 12 21z" />
    </svg>
)

/**
 * The title screen as a printed ticket.
 *
 * The code is the largest object on the page — set in mono amber above a perforation rule, the way
 * a stub carries its number. Everything the viewer needs to act on (play, download, save, share)
 * and every fact we actually hold sits below the tear line, in the small type a ticket uses.
 *
 * Clicking the code copies it: the funnel's next step is often "paste this into the bot", so the
 * code has to leave the page as easily as it arrived.
 */
export default function TitleTicket({ data, onWatch, onDownload, hasDownloads }: TitleTicketProps) {
    const fav = useIsFavorite(data.id)
    const code = filmCode(data)
    const [toast, setToast] = useState<string | null>(null)
    const { origTitle, synopsis } = splitDescription(data.description)
    const syn = splitBilingual(synopsis)

    // Default the synopsis language to the stored preference, but only offer RU when a Russian
    // half actually exists.
    const prefRu = (() => {
        try {
            return localStorage.getItem('tezkino.lang') === 'ru'
        } catch {
            return false
        }
    })()
    const [synLang, setSynLang] = useState<'uz' | 'ru'>(prefRu && syn.ru ? 'ru' : 'uz')
    const hasBoth = Boolean(syn.uz && syn.ru)
    const synText = synLang === 'ru' && syn.ru ? syn.ru : (syn.uz ?? syn.ru)

    const isEpisodic = data.content_type === 'series' || data.content_type === 'cartoon'
    // A 0.0 score is missing data wearing a number — it is omitted, not printed as a bad rating.
    const hasRating = data.rating !== null && !Number.isNaN(data.rating) && data.rating > 0
    const genre = displayGenre(data.genre)

    useEffect(() => {
        if (!toast) return
        const t = window.setTimeout(() => setToast(null), 1800)
        return () => window.clearTimeout(t)
    }, [toast])

    const copyCode = async () => {
        hapticImpact('light')
        try {
            await navigator.clipboard.writeText(String(code))
            setToast('Kod nusxalandi')
        } catch {
            setToast('Nusxalab bo‘lmadi')
        }
    }

    const share = async () => {
        hapticImpact('light')
        const url = window.location.href
        try {
            if (navigator.share) {
                await navigator.share({ title: data.title, url })
                return
            }
            await navigator.clipboard.writeText(url)
            setToast('Havola nusxalandi')
        } catch {
            // Share sheet cancelled, or the clipboard was blocked — nothing to report.
        }
    }

    // Only facts backed by real data — no fabricated runtime or age rating.
    const facts: Array<[string, string]> = []
    if (data.release_year != null) facts.push(['Yil', String(data.release_year)])
    if (genre) facts.push(['Janr', genre])
    if (data.country) facts.push(['Mamlakat', data.country])
    facts.push(['Ovoz', languageLabel(data.language)])
    if (hasRating) facts.push(['Reyting', `★ ${formatRating(data.rating)}`])
    facts.push(['Ko‘rishlar', formatViews(data.views_count)])
    if (isEpisodic && data.episodes.length > 0) facts.push(['Qismlar', String(data.episodes.length)])

    return (
        <section className="tk" aria-label="Bilet">
            <div className="tk__stub">
                <div className="tk__codewrap">
                    <span className="tk__label">Film kodi</span>
                    <button type="button" className="tk__code" onClick={copyCode}>
                        {groupCode(code)}
                    </button>
                    <span className="tk__hint">Bosing — nusxalanadi</span>
                </div>

                <div className="tk__plate">
                    {data.poster_url ? (
                        <img className="tk__img" src={data.poster_url} alt="" />
                    ) : (
                        <span className="tk__blank" aria-hidden="true">
                            {String(code).slice(-2)}
                        </span>
                    )}
                </div>
            </div>

            <div className="tk__perf" aria-hidden="true" />

            <div className="tk__body">
                <h1 className="tk__title">{data.title}</h1>
                {origTitle && isCleanOrig(origTitle) && <p className="tk__orig">{origTitle}</p>}

                <dl className="tk__facts">
                    {facts.map(([k, v]) => (
                        <div className="tk__fact" key={k}>
                            <dt>{k}</dt>
                            <dd>{v}</dd>
                        </div>
                    ))}
                </dl>

                <div className="tk__acts">
                    <button type="button" className="btn btn--primary" onClick={onWatch}>
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                            <path d="M8 5.14v13.72L19 12z" />
                        </svg>
                        Onlayn ko‘rish
                    </button>
                    {hasDownloads && (
                        <button type="button" className="btn btn--ghost" onClick={onDownload}>
                            Yuklab olish
                        </button>
                    )}
                    <button
                        type="button"
                        className={`btn btn--quiet${fav ? ' is-on' : ''}`}
                        aria-pressed={fav}
                        onClick={() => {
                            hapticImpact('light')
                            toggleFavorite(data)
                        }}
                    >
                        <HeartIcon filled={fav} />
                        {fav ? 'Saqlangan' : 'Saqlash'}
                    </button>
                    <button type="button" className="btn btn--quiet" onClick={share}>
                        Ulashish
                    </button>
                </div>

                {synText && (
                    <div className="tk__syn">
                        {hasBoth && (
                            <div className="tk__lang" role="tablist" aria-label="Til">
                                <button
                                    type="button"
                                    role="tab"
                                    aria-selected={synLang === 'uz'}
                                    className={`tk__langbtn${synLang === 'uz' ? ' is-on' : ''}`}
                                    onClick={() => setSynLang('uz')}
                                >
                                    O‘zbekcha
                                </button>
                                <button
                                    type="button"
                                    role="tab"
                                    aria-selected={synLang === 'ru'}
                                    className={`tk__langbtn${synLang === 'ru' ? ' is-on' : ''}`}
                                    onClick={() => setSynLang('ru')}
                                >
                                    Ruscha
                                </button>
                            </div>
                        )}
                        <p className="tk__syntext">{synText}</p>
                    </div>
                )}
            </div>

            <div className="toast" role="status" aria-live="polite">
                {toast && <span className="toast__body">{toast}</span>}
            </div>
        </section>
    )
}
