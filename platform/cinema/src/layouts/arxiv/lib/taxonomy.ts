/**
 * The archive's finding aid: the axes the catalogue can actually be cut on.
 *
 * Concept C's filter rail is a dense text list, not an icon grid, so the
 * genre entries are plain labels — the handoff's line-icon paths are gone.
 * Each label doubles as the `genre` browse param sent to the API.
 *
 * `Treyler` and `Xorij` exist in the source data's genre column but are a
 * content type and an origin, not genres, so they are deliberately absent
 * here and suppressed on the card (the quality floor bans showing a content
 * type as a genre).
 */
import type { CatalogContentType } from '../../../lib/api'

export const CONTENT_TYPES: Array<{ type: CatalogContentType; label: string }> = [
    { type: 'movie', label: 'Kinolar' },
    { type: 'series', label: 'Seriallar' },
    { type: 'cartoon', label: 'Multfilmlar' },
]

/** Genre labels present in the catalogue, in rough order of holdings. */
export const GENRES: string[] = [
    'Jangari',
    'Drama',
    'Komediya',
    'Triller',
    'Melodrama',
    "Qo'rqinchli",
    'Tarixiy',
    'Ilmiy-fantastika',
    'Sarguzasht',
    'Detektiv',
    'Fantastika',
    'Fentezi',
    'Multfilm',
    'Oilaviy',
    'Sport',
    'Musiqiy',
    'Hujjatli',
]

/** Values in the source `genre` column that are not genres — never shown as one. */
const NON_GENRES = new Set(['treyler', 'xorij'])

/** True when a raw genre string is a real genre worth printing on a card. */
export function isRealGenre(genre: string | null | undefined): genre is string {
    const g = genre?.trim().toLowerCase()
    return Boolean(g) && !NON_GENRES.has(g!)
}

/** Minimum-rating cuts. The catalogue's ratings are sparse, so the steps are coarse. */
export const RATING_STEPS: Array<{ value: number; label: string }> = [
    { value: 9, label: '9,0 va yuqori' },
    { value: 8, label: '8,0 va yuqori' },
    { value: 7, label: '7,0 va yuqori' },
    { value: 6, label: '6,0 va yuqori' },
]

/** Audio-track cuts. The catalogue stores only these two languages. */
export const LANGUAGES: Array<{ value: string; label: string }> = [
    { value: 'uzbek', label: "O'zbekcha" },
    { value: 'russian', label: 'Ruscha' },
]

/** The catalogue's release span, newest first. */
export const YEAR_MIN = 1980
export const YEAR_MAX = new Date().getFullYear() + 1

/** Years grouped into decades, newest decade first, newest year first. */
export function yearDecades(): Array<{ decade: number; years: number[] }> {
    const out: Array<{ decade: number; years: number[] }> = []
    const topDecade = Math.floor(YEAR_MAX / 10) * 10
    for (let d = topDecade; d >= YEAR_MIN; d -= 10) {
        const years: number[] = []
        for (let y = Math.min(d + 9, YEAR_MAX); y >= Math.max(d, YEAR_MIN); y--) years.push(y)
        if (years.length > 0) out.push({ decade: d, years })
    }
    return out
}
