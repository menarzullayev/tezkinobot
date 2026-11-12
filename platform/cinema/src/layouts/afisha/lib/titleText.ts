/**
 * Presentation-layer clean-up for catalog text.
 *
 * The AsilMedia ingest carries search-engine bait inside the title and description
 * fields — "… Uzbek tilida 2019 O'zbekcha tarjima kino HD", "tas-ix skachat", trailing
 * "1080p". That copy was written for a crawler, and on a poster wall it is noise the eye
 * has to step over on every card. The data stays as it is; this only decides how much of
 * it reaches the screen.
 *
 * Deliberately conservative: it cuts at a known marker and tidies what dangles. It never
 * rewrites a title, and if cutting would leave nothing it keeps the original.
 */

/** Vocabulary that only ever appears in an SEO tail, never in a real Uzbek film title. */
const SEO_MARKER =
    /\s*[-–—|,(]?\s*\b(uzbek\s+tilida|o['’ʼ]?zbek(cha)?\s+tarjima|tarjima\s+kino|tas-?ix|skachat|download|смотреть\s+онлайн|full\s*hd|\d{3,4}p)\b/i

/** Trailing junk left behind by a cut, or already present in the source. */
const DANGLING = /[\s.,;:|/\\–—-]*[([{]?\s*$/

/**
 * The film title as it should be shown: the name, without the crawler bait.
 *
 * "2040-Kelajak kutmoqda Uzbek tilida 2019" → "2040-Kelajak kutmoqda"
 * "Кровоточащая сталь ("                    → "Кровоточащая сталь"
 */
export function cleanTitle(raw: string): string {
    const match = raw.match(SEO_MARKER)
    const cut = match ? raw.slice(0, match.index) : raw
    const tidied = cut.replace(DANGLING, '').trim()
    return tidied || raw.trim()
}

/**
 * Values that arrive in the `genre` column but are not genres: a content type
 * ("Treyler", "Kino", "Serial"), an origin ("Xorij", "Uzbek"), or a release state
 * ("Premyera", "Yangi"). Showing them where a genre belongs tells the viewer nothing
 * about the film and makes the catalog look mislabelled, so they are dropped.
 */
const NOT_A_GENRE =
    /^(treyler|trailer|anons|xorij(iy)?|chet\s*el|uzbek|o['’ʼ]?zbek(cha)?(\s+film)?|tarjima|kino|film|serial|premyera|yangi|top|hd)$/i

/** The genre if it really is one, otherwise null — the meta line just omits the slot. */
export function cleanGenre(genre: string | null | undefined): string | null {
    const g = genre?.trim()
    if (!g || NOT_A_GENRE.test(g)) return null
    return g
}

/**
 * Where the synopsis stops being prose.
 *
 * Source descriptions end with the CMS's own field template — `[xfgiven_serialpart301] 301
 * [/xfgiven_serialpart301]` and the key/value dump that follows it. That is broken markup, not
 * a plot; everything it would tell the viewer (genre, year, episode count) is already on the
 * page as real fields.
 */
const TEMPLATE_TAIL = /\[\/?xfgiven/i

/** The readable half of a description: prose up to the CMS template dump. */
export function cleanSynopsis(text: string | null): string | null {
    if (!text) return null
    const cut = text.split(TEMPLATE_TAIL)[0] ?? text
    return cut.replace(DANGLING, '').trim() || null
}
