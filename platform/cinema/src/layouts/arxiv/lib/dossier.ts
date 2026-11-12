/**
 * Turn a catalog `description` blob into a catalogue record.
 *
 * The AsilMedia ingest concatenates the synopsis with a set of labelled lines
 * ("Rejissyor:", "Aktyorlar:", "Holat:", "Janr:", "Asl nom:"). Concept C's
 * dossier is information-dense, so those fields are lifted out into real rows
 * instead of being dumped into the reader's paragraph.
 *
 * Everything here is presentation-only parsing of data the catalog already
 * returns: nothing is fabricated, and any field the blob does not carry simply
 * comes back null so the dossier omits that row.
 */

export interface DossierRecord {
    /** The human synopsis, with every labelled line removed. */
    synopsis: string | null
    /** The "Asl nom:" line, only when it reads like a genuine title. */
    origTitle: string | null
    director: string | null
    actors: string[]
    /** Episode/airing status, e.g. "Qismlar 1". Null when absent or unreadable. */
    status: string | null
    /** Genres as listed in the blob (often Russian) — supplementary to `genre`. */
    genres: string[]
}

/**
 * The ingest's "Asl nom" is frequently a keyword-stuffed SEO string rather than
 * a real alternate title, and printing it on screen is explicitly banned.
 */
const SEO_NOISE =
    /tarjima|skachat|tas-?ix|full\s*hd|uzbek\s+tilida|o['’ʼ]?zbekcha|premyera|treyler|\d{3,4}p|\bmp4\b|download|смотреть|онлайн/i

/**
 * CMS leftovers such as `[xfgiven_serialpart301] 301 [/xfgiven_serialpart301]`.
 * The paired form is dropped whole — the value between the tags is template
 * plumbing, not content — before any stray unmatched tag is swept up.
 */
const CMS_BLOCK = /\[xf[a-z]*_?[^\]]*\][\s\S]*?\[\/xf[a-z]*_?[^\]]*\]/gi
const CMS_TAG = /\[\/?xf[a-z]*_?[^\]]*\]/gi

/**
 * The public accession number for a title.
 *
 * `direct_code` is the canonical reel code when the backend has one. Otherwise
 * `custom_code` — but the ingest writes it as `am-<numeric_id>`, which is an
 * internal form, so that case falls through to the plain numeric id: the same
 * number `/code/:numericId` resolves and the bot accepts. Uniform digits also
 * let the codes align into a readable column down the grid.
 */
export function filmCode(item: {
    numeric_id: number
    custom_code?: string | null
    direct_code?: string | null
}): string {
    const direct = item.direct_code?.trim()
    if (direct) return direct
    const custom = item.custom_code?.trim()
    if (custom && !/^am-\d+$/i.test(custom)) return custom
    return String(item.numeric_id)
}

/**
 * Trailing SEO padding the source appends to some titles, e.g.
 * "2040-Kelajak kutmoqda Uzbek tilida 2019". Only the tail is stripped, and
 * only tokens that are unambiguously search bait — a descriptive suffix such
 * as "Hind kinosi" is left alone, because removing it would leave titles that
 * collide with one another.
 */
const TITLE_TAIL =
    /(?:[\s\-–—|,.]*\b(?:uzbek\s*tilida|o['’ʼ]?zbek(?:cha)?\s*tilida|tas-?ix|skachat|tarjima|full\s*hd|hd|uhd|4k|\d{3,4}p|mp4|premyera|onlayn|смотреть|онлайн|\d{4})\b)+\s*$/i

/**
 * The title as it should appear in the catalogue.
 *
 * Cards and headings must never show the keyword-stuffed form, so the SEO tail
 * is trimmed. If trimming would leave nothing, the original is kept — a wrong
 * title is worse than a noisy one.
 */
export function cleanTitle(title: string): string {
    const trimmed = title
        .replace(TITLE_TAIL, '')
        // The scrape also truncates mid-parenthetical, leaving titles ending in a
        // dangling "(" or "[". Drop the orphaned opener and anything after it.
        .replace(/\s*[([{][^)\]}]*$/, '')
        .replace(/\s+/g, ' ')
        .trim()
    return trimmed.length >= 2 ? trimmed : title.trim()
}

/**
 * True when a rating is worth printing. The source writes 0 for "not rated"
 * rather than leaving the column null, and "★ 0.0" on a card is noise, not
 * information — so a zero is treated the same as an absent score.
 */
export function hasRating(rating: number | null | undefined): rating is number {
    return typeof rating === 'number' && Number.isFinite(rating) && rating > 0
}

const LABELS: Array<{ key: keyof DossierRecord | 'orig'; re: RegExp }> = [
    { key: 'director', re: /^\s*rejissyor\s*[:：]\s*(.+)$/i },
    { key: 'actors', re: /^\s*aktyorlar\s*[:：]\s*(.+)$/i },
    { key: 'status', re: /^\s*holat\s*[:：]\s*(.+)$/i },
    { key: 'genres', re: /^\s*janr\s*[:：]\s*(.+)$/i },
    { key: 'orig', re: /^\s*asl\s*nom\s*[:：]\s*(.+)$/i },
]

function clean(value: string): string {
    return value.replace(CMS_BLOCK, ' ').replace(CMS_TAG, ' ').replace(/\s+/g, ' ').trim()
}

/**
 * The alternate title worth printing beside the heading.
 *
 * The source writes "Asl nom" as `<same title> / <original>`, so the half that
 * merely repeats the heading is dropped and only the genuinely new name shows.
 * Returns null when nothing is left.
 */
export function altTitle(orig: string | null, title: string): string | null {
    if (!orig) return null
    const norm = (s: string) => s.replace(/\s+/g, ' ').trim().toLowerCase()
    const parts = orig
        .split('/')
        .map((p) => p.trim())
        .filter((p) => p && norm(p) !== norm(title))
    const rest = parts.join(' / ')
    return rest && norm(rest) !== norm(title) ? rest : null
}

/**
 * Keep only the entries in a quality list that actually name a quality. The
 * backend also stores internal variant keys ("src1", "src2"); printing those as
 * "Sifat" would be meaningless, so they are dropped and the row disappears when
 * nothing real is left.
 */
export function realQualities(labels: string[] | null | undefined): string[] {
    if (!Array.isArray(labels)) return []
    return labels.filter((q) => /^(\d{3,4}p|4k|uhd|fhd|hd|sd)$/i.test(q.trim()))
}

function splitList(value: string): string[] {
    return clean(value)
        .split(/\s*[,;/]\s*/)
        .map((part) => part.trim())
        .filter(Boolean)
}

/** Parse the description blob into a catalogue record. */
export function parseDossier(description: string | null | undefined): DossierRecord {
    const record: DossierRecord = {
        synopsis: null,
        origTitle: null,
        director: null,
        actors: [],
        status: null,
        genres: [],
    }
    if (!description) return record

    const rest: string[] = []
    // A labelled line can wrap; once one is matched, its continuation lines
    // (indented, no new label) belong to it rather than to the synopsis.
    let consuming = false

    for (const line of description.split(/\r?\n/)) {
        const matched = LABELS.find((l) => l.re.test(line))
        if (matched) {
            consuming = true
            const value = line.match(matched.re)![1]!
            switch (matched.key) {
                case 'director':
                    record.director ??= clean(value) || null
                    break
                case 'actors':
                    if (record.actors.length === 0) record.actors = splitList(value)
                    break
                case 'status':
                    record.status ??= clean(value) || null
                    break
                case 'genres':
                    if (record.genres.length === 0) record.genres = splitList(value)
                    break
                case 'orig': {
                    const orig = clean(value)
                    // Only a short, noise-free string is a genuine alternate title.
                    if (record.origTitle === null && orig.length <= 60 && !SEO_NOISE.test(orig)) {
                        record.origTitle = orig
                    }
                    break
                }
            }
            continue
        }
        if (line.trim() === '') {
            consuming = false
            rest.push(line)
            continue
        }
        if (consuming) continue
        rest.push(line)
    }

    record.synopsis = rest.join('\n').replace(CMS_BLOCK, ' ').replace(CMS_TAG, ' ').replace(/\n{3,}/g, '\n\n').trim() || null
    return record
}
