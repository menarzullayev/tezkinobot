import { useState } from 'react'
import type { CatalogDetail } from '../../../lib/api'
import { formatRating, languageLabel, metaLine, splitBilingual, splitDescription } from '../../../lib/format'
import { toneForSeed } from '../lib/tone'
import { toggleFavorite, useIsFavorite } from '../../../lib/favorites'
import { hapticImpact } from '../../../lib/telegram'
import { cleanGenre, cleanSynopsis, cleanTitle } from '../lib/titleText'
import CodeStamp, { filmCode } from './CodeStamp'

interface TitleHeroProps {
    data: CatalogDetail
    /** Start playback (scrolls to + triggers the gated inline player). */
    onWatch: () => void
    /** Jump to the download list (only meaningful when downloads exist). */
    onDownload: () => void
    /** Whether a "Yuklab olish" CTA should be offered (media files present). */
    hasDownloads: boolean
}

const PlayGlyph = () => (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
        <path d="M8 5.14v13.72L19 12z" />
    </svg>
)
const BookmarkGlyph = ({ filled }: { filled: boolean }) => (
    <svg width="15" height="15" viewBox="0 0 24 24" fill={filled ? 'currentColor' : 'none'} stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M6 4h12v16l-6-4-6 4z" />
    </svg>
)
const ShareGlyph = () => (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <circle cx="6" cy="12" r="2.2" />
        <circle cx="17.5" cy="6" r="2.2" />
        <circle cx="17.5" cy="18" r="2.2" />
        <path d="M8 11 15.5 7M8 13l7.5 4" />
    </svg>
)
const DownloadGlyph = () => (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M12 4v11m0 0 4-4m-4 4-4-4M5 20h14" />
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

/**
 * The title screen's opening frame: the poster as a full-bleed backdrop, the name set
 * large in the condensed display face, and the film code enlarged into a real ticket
 * stamp you can click to copy.
 *
 * This is where the signature pays off. On a card the stamp is a 10px stub; here it is
 * the size of a button, perforated top and bottom, and it does the one thing a code is
 * for — it goes to the clipboard so the viewer can paste it into the bot.
 */
export default function TitleHero({ data, onWatch, onDownload, hasDownloads }: TitleHeroProps) {
    const fav = useIsFavorite(data.id)
    const [copied, setCopied] = useState(false)
    const { origTitle, synopsis } = splitDescription(data.description)
    const syn = splitBilingual(cleanSynopsis(synopsis))
    const [synLang, setSynLang] = useState<'uz' | 'ru'>(syn.uz ? 'uz' : 'ru')
    const hasBoth = Boolean(syn.uz && syn.ru)
    const synText = synLang === 'ru' && syn.ru ? syn.ru : syn.uz ?? syn.ru
    const hasRating = data.rating !== null && !Number.isNaN(data.rating)

    // Only meta pieces backed by real data (no runtime / age-rating fabrication).
    const meta = metaLine([data.release_year, data.country, cleanGenre(data.genre), languageLabel(data.language)])

    const onShare = async () => {
        hapticImpact('light')
        const url = window.location.href
        try {
            if (navigator.share) {
                await navigator.share({ title: cleanTitle(data.title), url })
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
            <div className="thero__media" style={{ background: toneForSeed(data.id) }}>
                {data.poster_url && <img className="thero__img" src={data.poster_url} alt="" aria-hidden="true" />}
                <div className="thero__fade" />
            </div>

            <div className="thero__inner">
                <h1 className="thero__title">{cleanTitle(data.title)}</h1>
                {origTitle && isCleanOrig(origTitle) && <div className="thero__orig">{origTitle}</div>}

                <div className="thero__meta">
                    {meta && <span>{meta}</span>}
                    {hasRating && <span className="rate">★ {formatRating(data.rating)}</span>}
                </div>

                <div className="thero__stamp">
                    <CodeStamp code={filmCode(data)} large copyable />
                </div>

                <div className="thero__cta">
                    <button type="button" className="btn btn--primary" onClick={onWatch}>
                        <PlayGlyph />
                        Tomosha
                    </button>
                    <button
                        type="button"
                        className={`btn btn--ghost${fav ? ' is-active' : ''}`}
                        aria-pressed={fav}
                        onClick={() => {
                            hapticImpact('light')
                            toggleFavorite(data)
                        }}
                    >
                        <BookmarkGlyph filled={fav} />
                        {fav ? 'Saqlangan' : 'Saqlash'}
                    </button>
                    <button type="button" className="btn btn--ghost" onClick={onShare}>
                        <ShareGlyph />
                        {copied ? 'Havola nusxalandi' : 'Ulashish'}
                    </button>
                    {hasDownloads && (
                        <button type="button" className="btn btn--ghost" onClick={onDownload}>
                            <DownloadGlyph />
                            Yuklab olish
                        </button>
                    )}
                </div>

                {synText && (
                    <div className="tsyn">
                        {hasBoth && (
                            <div className="tsyn__tabs" role="tablist" aria-label="Matn tili">
                                <button
                                    type="button"
                                    role="tab"
                                    aria-selected={synLang === 'uz'}
                                    className={`chip${synLang === 'uz' ? ' is-active' : ''}`}
                                    onClick={() => setSynLang('uz')}
                                >
                                    O'zbekcha
                                </button>
                                <button
                                    type="button"
                                    role="tab"
                                    aria-selected={synLang === 'ru'}
                                    className={`chip${synLang === 'ru' ? ' is-active' : ''}`}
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
        </section>
    )
}
