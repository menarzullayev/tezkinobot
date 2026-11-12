/**
 * Browse taxonomy shown in the kiosk: content types, a year range, and the genre list.
 *
 * Concept B is signage, not illustration — a departure board labels its rows in type, so the
 * handoff's genre line-icons (SVG paths) are gone and each genre is just its Uzbek label. That
 * label doubles as the `genre` browse param sent to useCatalogBrowseInfinite. (If the backend
 * stores a different genre string, that filter simply returns an empty state — honest wiring,
 * not fabricated data.)
 */
import type { CatalogContentType } from '../../../lib/api'

export const CONTENT_TYPES: Array<{ type: CatalogContentType; label: string }> = [
    { type: 'movie', label: 'Kinolar' },
    { type: 'series', label: 'Seriallar' },
    { type: 'cartoon', label: 'Multfilmlar' },
]

/** Year chips — newest first. */
export const YEARS: number[] = [2026, 2025, 2024, 2023, 2022, 2021, 2020, 2019]

/**
 * Source-catalog noise that arrives in the free-text `genre` column but is not a genre — content
 * types, provenance flags and SEO tokens ("Xorij", "Treyler", "Uzbek tilida"). Showing these where
 * a genre belongs is the exact mislabelling the design floor forbids, so they are dropped and the
 * cell simply goes away. The content type is NOT substituted in their place: it is already carried
 * by the Tur filter, and printing it as a genre would repeat the same mistake in a nicer font.
 */
const GENRE_NOISE = /^(xorij|treyler|trailer|kino|film|serial|multfilm|premyera|yangi|tarjima|uzbek|o['’ʼ]?zbek(cha)?( tilida)?)$/i

/**
 * The genre line for a card, or null when nothing honest is left to print. The column is free text
 * and often multi-valued ("Drama, Triller"), so it is split, cleaned token by token, and rejoined.
 */
export function displayGenre(genre: string | null | undefined): string | null {
    if (!genre) return null
    const kept = genre
        .split(/[,/|;·]/)
        .map((t) => t.trim())
        .filter((t) => t.length > 0 && !GENRE_NOISE.test(t))
    return kept.length > 0 ? kept.join(' · ') : null
}

/** Genre labels. The label IS the value sent as the `genre` browse param. */
export const GENRES: string[] = [
    'Jangari',
    'Komediya',
    'Triller',
    'Drama',
    'Oilaviy',
    'Multfilm',
    'Fantastika',
    'Ilmiy-fantastika',
    "Qo'rqinchli",
    'Melodrama',
    'Detektiv',
    'Tarixiy',
    'Sarguzasht',
    'Hujjatli',
    'Sport',
    'Musiqiy',
    'Fentezi',
]
