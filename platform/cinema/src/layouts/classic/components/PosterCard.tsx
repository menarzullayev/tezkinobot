import { Link } from 'react-router-dom'
import type { CatalogItem } from '../../../lib/api'
import { contentTypeLabel, formatRating } from '../../../lib/format'
import { qualityLabel, toneForSeed } from '../../../lib/tone'
import { toggleFavorite, useIsFavorite } from '../../../lib/favorites'
import { GENRES } from '../../../lib/taxonomy'

interface PosterCardProps {
    item: CatalogItem
    /** Optional episode/label line shown above the title (e.g. "3-fasl"). */
    ep?: string
    /** Optional 0–100 watch progress bar. */
    progress?: number
}

const HeartFilled = () => (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="var(--accent, #c96442)" stroke="var(--accent, #c96442)" strokeWidth="1.5" aria-hidden="true">
        <path d="M12 21s-7-4.5-9.5-9C1 9 2.5 5.3 6 5.3c2 0 3.2 1.3 4 2.4.8-1.1 2-2.4 4-2.4 3.5 0 5 3.7 3.5 6.7C19 16.5 12 21 12 21z" />
    </svg>
)

const HeartOutline = () => (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#faf9f5" strokeWidth="1.8" aria-hidden="true">
        <path d="M12 21s-7-4.5-9.5-9C1 9 2.5 5.3 6 5.3c2 0 3.2 1.3 4 2.4.8-1.1 2-2.4 4-2.4 3.5 0 5 3.7 3.5 6.7C19 16.5 12 21 12 21z" />
    </svg>
)

/** Real genre labels — anything else in `item.genre` is a content type or category, not a genre. */
const REAL_GENRES = new Set(GENRES.map((g) => g.label.toLocaleLowerCase('uz')))

/**
 * Ingest hozircha yilni sarlavha/URL'dan regex bilan chiqaradi va ba'zan film nomidagi sonni
 * yoki URL post ID'sini yil deb oladi. Imkonsiz yil ko'rsatilmaydi — yil yo'q yozuv kabi chiziladi.
 */
function plausibleYear(year: number | null): number | null {
    if (year === null) return null
    return year >= 1888 && year <= new Date().getFullYear() + 1 ? year : null
}

/** Crawler ba'zi sarlavhalarni yarmidan kesib, osilgan qavs qoldiradi ("Dikiy («). */
function tidyTitle(title: string): string {
    return title.replace(/[\s([{«–—-]+$/u, '').trim() || title
}

/**
 * Reyting AsilMedia'da umuman yo'q — u ovoz nisbatidan yasaladi, shuning uchun deyarli hamma
 * yozuv aniq 10.0 yoki 0.0 ga yopishadi. Bu ikki chegara qiymati ko'rsatilmaydi.
 */
function meaningfulRating(rating: number | null): number | null {
    if (rating === null || Number.isNaN(rating)) return null
    return rating > 0 && rating < 10 ? rating : null
}

/**
 * Serial uchun "nechanchi qismgacha chiqqan" rozetkasi.
 *
 * Ingest `properties.episode_badge` ga manba sahifasidagi xom qatorni yozadi:
 * `"Qismlar 1 2 3 … 16 [xfgiven_serialpart301] 301 [/xfg…"`. Kvadrat qavsdan boshlanadigan
 * qism — manba CMS'ining shabloni, undagi sonlar qism raqami emas, shuning uchun avval kesiladi.
 *
 * Saqlangan qiymat 80 belgida qirqiladi (DB ustuni cheklovi). Ro'yxat shablongacha yetib
 * ulgurmasdan kesilgan bo'lsa — oxirgi son haqiqiy emas, shunchaki kesilish joyi (amalda 27).
 * Bunday holda aniq son o'rniga "27+" ko'rsatiladi: kam ko'rsatish noto'g'ri ko'rsatishdan afzal.
 */
const EPISODE_BADGE_MAX_LEN = 80

function episodeLabel(properties: Record<string, unknown> | null | undefined): string | null {
    const raw = properties?.episode_badge
    if (typeof raw !== 'string') return null
    const head = raw.split('[')[0]
    const match = head.match(/qismlar\s+([\d\s]+)/i)
    if (!match) return null
    const numbers = match[1]
        .trim()
        .split(/\s+/)
        .map(Number)
        .filter((n) => Number.isInteger(n) && n > 0 && n < 1000)
    if (!numbers.length) return null
    // Qavs umuman uchramagan + qiymat to'liq uzunlikda ⇒ ro'yxat kesilgan.
    const truncated = raw.length >= EPISODE_BADGE_MAX_LEN && !raw.includes('[')
    const last = Math.max(...numbers)
    return truncated ? `${last}+ qism` : `${last}-qism`
}

/**
 * The catalog poster from the handoff (Poster.dc.html): 2:3 frame, quality badge,
 * fav heart, hover play, Newsreader title, genre·year·★rating, optional progress.
 *
 * The frame is a real <Link> (open-in-new-tab works); the fav <button> is a sibling
 * so we never nest interactive controls. The gradient "tone" is the background until
 * the catalog ships `poster_url`, at which point the real image is used with the tone
 * as a fallback layer beneath it.
 */
export default function PosterCard({ item, ep, progress }: PosterCardProps) {
    const fav = useIsFavorite(item.id)
    // Faqat haqiqiy janr chiziladi; "Treyler"/"Xorij" kabi kategoriya qiymatlari kontent turiga tushadi.
    const rawGenre = item.genre?.trim()
    const genre =
        rawGenre && REAL_GENRES.has(rawGenre.toLocaleLowerCase('uz'))
            ? rawGenre
            : contentTypeLabel(item.content_type)
    const rating = meaningfulRating(item.rating)
    const year = plausibleYear(item.release_year)
    const title = tidyTitle(item.title)
    const quality = qualityLabel(item.file_type)
    // Rail o'zi `ep` uzatsa (masalan "3-fasl") u ustun; aks holda serial uchun katalog
    // ma'lumotidan "N-qism" chiqariladi — bu bosh sahifadagi eng foydali bitta signal.
    const episode = ep ?? (item.content_type === 'series' ? episodeLabel(item.properties) : null)
    const tone = toneForSeed(item.id)
    const posterUrl = item.poster_url ?? null
    // "Yangi" = a current-year release (premiere). Cheap, honest recency cue on the card.
    const isNew = year === new Date().getFullYear()

    return (
        <div className="pcard">
            {/* The frame is poster art, so the badges and the favourite toggle floating on
                it are Clear glass — they dim the artwork under themselves to stay readable
                rather than tinting it. The card itself stays solid: it is content. */}
            <Link
                to={`/title/${item.id}`}
                className="pcard__frame"
                data-glass-context="media"
                aria-label={title}
            >
                <div className="pcard__tone" style={{ background: tone }} aria-hidden="true" />
                {posterUrl && <img className="pcard__img" src={posterUrl} alt="" loading="lazy" decoding="async" />}
                <div className="pcard__sheen" aria-hidden="true" />
                <div className="pcard__shade" aria-hidden="true" />
                {quality && <span className="pcard__badge">{quality}</span>}
                {isNew && <span className="pcard__new">Yangi</span>}
                <div className="pcard__play" aria-hidden="true">
                    <span>
                        <svg width="17" height="17" viewBox="0 0 24 24" fill="currentColor">
                            <path d="M8 5.14v13.72L19 12z" />
                        </svg>
                    </span>
                </div>
                <div className="pcard__caption">
                    {episode && <span className="pcard__eppill">{episode}</span>}
                    <div className="pcard__title">{title}</div>
                    <div className="pcard__meta">
                        <span>{genre}</span>
                        {year != null && (
                            <>
                                <span className="dot-sep">·</span>
                                <span>{year}</span>
                            </>
                        )}
                        {rating != null && (
                            <>
                                <span className="dot-sep">·</span>
                                <span className="pcard__rate">★ {formatRating(rating)}</span>
                            </>
                        )}
                    </div>
                </div>
                {typeof progress === 'number' && progress > 0 && (
                    <div className="pcard__progress" aria-hidden="true">
                        <i style={{ width: `${Math.min(100, progress)}%` }} />
                    </div>
                )}
            </Link>
            <button
                type="button"
                className="pcard__fav"
                aria-label={fav ? 'Sevimlilardan olib tashlash' : 'Sevimlilarga qo‘shish'}
                aria-pressed={fav}
                onClick={(e) => {
                    e.preventDefault()
                    e.stopPropagation()
                    toggleFavorite(item)
                }}
            >
                {fav ? <HeartFilled /> : <HeartOutline />}
            </button>
        </div>
    )
}
