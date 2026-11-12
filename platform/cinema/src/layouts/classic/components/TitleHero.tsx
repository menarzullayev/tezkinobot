import { useState } from 'react'
import type { CatalogDetail } from '../../../lib/api'
import { formatRating, languageLabel, splitBilingual, splitDescription } from '../../../lib/format'
import { toneForSeed } from '../../../lib/tone'
import { toggleFavorite, useIsFavorite } from '../../../lib/favorites'
import { hapticImpact } from '../../../lib/telegram'

interface TitleHeroProps {
    data: CatalogDetail
    /** Start playback (scrolls to + triggers the gated inline player). */
    onWatch: () => void
    /** Jump to the download list (only meaningful when downloads exist). */
    onDownload: () => void
    /** Whether a "Yuklab olish" CTA should be offered (media files present). */
    hasDownloads: boolean
}

const BookmarkIcon = ({ filled }: { filled: boolean }) => (
    <svg width="16" height="16" viewBox="0 0 24 24" fill={filled ? 'currentColor' : 'none'} stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M6 4h12v16l-6-4-6 4z" />
    </svg>
)

// The AsilMedia "Asl nom" is a keyword-stuffed SEO string, not a genuine alternate title,
// so the orig line is shown only when it reads like a clean short name (no SEO markers,
// not overly long). Keeps the slot for future clean data without displaying source noise.
const SEO_NOISE =
    /tarjima|skachat|tas-?ix|full\s*hd|uzbek\s+tilida|o['’ʼ]?zbekcha|premyera|treyler|\d{3,4}p|\bmp4\b|download|смотреть|онлайн/i
function isCleanOrig(s: string): boolean {
    return s.length <= 60 && !SEO_NOISE.test(s)
}

const ShareIcon = () => (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <circle cx="6" cy="12" r="2.2" />
        <circle cx="17.5" cy="6" r="2.2" />
        <circle cx="17.5" cy="18" r="2.2" />
        <path d="M8 11 15.5 7M8 13l7.5 4" />
    </svg>
)

/**
 * Immersive dark hero for the title screen: tone (or blurred poster) backdrop, poster,
 * title + original title, meta line, tag chips, secondary actions (Saqlash / Ulashish)
 * and the primary CTAs (Onlayn ko'rish / Yuklab olish), followed by the synopsis.
 */
export default function TitleHero({ data, onWatch, onDownload, hasDownloads }: TitleHeroProps) {
    const fav = useIsFavorite(data.id)
    const [copied, setCopied] = useState(false)
    const tone = toneForSeed(data.id)
    const { origTitle, synopsis } = splitDescription(data.description)
    const syn = splitBilingual(synopsis)
    // Default the synopsis language to the top bar's UZ/RU preference, but only offer RU
    // when a Russian half actually exists.
    const prefRu = (() => {
        try {
            return localStorage.getItem('tezkino.lang') === 'ru'
        } catch {
            return false
        }
    })()
    const [synLang, setSynLang] = useState<'uz' | 'ru'>(prefRu && syn.ru ? 'ru' : 'uz')
    const hasBoth = Boolean(syn.uz && syn.ru)
    const synText = synLang === 'ru' && syn.ru ? syn.ru : syn.uz ?? syn.ru
    const isEpisodic = data.content_type === 'series' || data.content_type === 'cartoon'
    const hasRating = data.rating !== null && !Number.isNaN(data.rating)

    // Only meta pieces backed by real data (no runtime / age-rating fabrication).
    const bits = [data.release_year, data.country, data.genre].filter(
        (b): b is string | number => b !== null && b !== undefined && b !== '',
    )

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
            // User cancelled the share sheet, or clipboard was blocked — nothing to do.
        }
    }

    return (
        <section className="thero">
            <div className="thero__bg" aria-hidden="true">
                <div className="thero__bg-tone" style={{ background: tone }} />
                {data.poster_url && <img className="thero__bg-img" src={data.poster_url} alt="" />}
                <div className="thero__scrim" />
                <div className="thero__scrim thero__scrim--side" />
            </div>

            <div className="thero__inner">
                <div className="thero__poster" style={{ background: tone }}>
                    {data.poster_url && <img className="thero__poster-img" src={data.poster_url} alt="" />}
                </div>

                <div className="thero__main">
                    <h1 className="thero__title">{data.title}</h1>
                    {origTitle && isCleanOrig(origTitle) && <div className="thero__orig">{origTitle}</div>}

                    <div className="thero__meta">
                        {bits.map((b, i) => (
                            <span key={i} className="thero__meta-item">
                                {i > 0 && <span className="thero__meta-dot">·</span>}
                                <span>{b}</span>
                            </span>
                        ))}
                        {hasRating && (
                            <span className="thero__meta-item">
                                {bits.length > 0 && <span className="thero__meta-dot">·</span>}
                                <span className="thero__rate">★ {formatRating(data.rating)}</span>
                            </span>
                        )}
                    </div>

                    <div className="tchips">
                        <span className="tchip">Til: {languageLabel(data.language)}</span>
                        <span className="tchip">Kod: {data.custom_code ?? data.numeric_id}</span>
                        {isEpisodic && data.episodes.length > 0 && (
                            <span className="tchip">{data.episodes.length} qism</span>
                        )}
                    </div>

                    <div className="tactions">
                        <button
                            type="button"
                            className={`tact${fav ? ' tact--active' : ''}`}
                            aria-pressed={fav}
                            onClick={() => {
                                hapticImpact('light')
                                toggleFavorite(data)
                            }}
                        >
                            <BookmarkIcon filled={fav} />
                            {fav ? 'Saqlangan' : 'Saqlash'}
                        </button>
                        <button type="button" className="tact" onClick={onShare}>
                            <ShareIcon />
                            {copied ? 'Havola nusxalandi' : 'Ulashish'}
                        </button>
                    </div>

                    <div className="tcta-row">
                        <button type="button" className="tcta tcta--primary" onClick={onWatch}>
                            <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                                <path d="M8 5.14v13.72L19 12z" />
                            </svg>
                            Onlayn ko‘rish
                        </button>
                        {hasDownloads && (
                            <button type="button" className="tcta tcta--ghost" onClick={onDownload}>
                                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                                    <path d="M12 4v11m0 0 4-4m-4 4-4-4M5 20h14" />
                                </svg>
                                Yuklab olish
                            </button>
                        )}
                    </div>

                    {synText && (
                        <div className="tsyn">
                            {hasBoth && (
                                <div className="tsyn__tabs" role="tablist" aria-label="Til">
                                    <button
                                        type="button"
                                        role="tab"
                                        aria-selected={synLang === 'uz'}
                                        className={`tsyn__tab${synLang === 'uz' ? ' is-active' : ''}`}
                                        onClick={() => setSynLang('uz')}
                                    >
                                        O‘zbekcha
                                    </button>
                                    <button
                                        type="button"
                                        role="tab"
                                        aria-selected={synLang === 'ru'}
                                        className={`tsyn__tab${synLang === 'ru' ? ' is-active' : ''}`}
                                        onClick={() => setSynLang('ru')}
                                    >
                                        Ruscha
                                    </button>
                                </div>
                            )}
                            <p className="tsyn__text">{synText}</p>
                        </div>
                    )}
                </div>
            </div>
        </section>
    )
}
