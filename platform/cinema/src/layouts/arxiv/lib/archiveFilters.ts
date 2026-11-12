/**
 * The archive's filter state, read from and written to the URL query.
 *
 * `browseParams.ts` is the shared codec for the four axes every concept has
 * (type / genre / year / sort) and is left untouched. Concept C adds two more
 * axes on top of the SAME query string, so a link still carries the whole cut
 * and a reload restores it exactly:
 *
 *   ?type=movie&genre=Drama&year=2024&rating=7&lang=uzbek&sort=rating
 *
 * `rating` maps to the API's `min_rating`. `lang` has no server-side param, so
 * it is applied to the rows already fetched — see `applyLanguage` and the note
 * the rail prints beside it. Everything else is a real server-side cut.
 */
import type { CatalogItem } from '../../../lib/api'
import { readBrowseFilters, type BrowseFilters } from '../../../lib/browseParams'

export type ArchiveKey = 'type' | 'genre' | 'year' | 'sort' | 'rating' | 'lang'

export interface ArchiveFilters extends BrowseFilters {
    /** Minimum rating (API `min_rating`), or null. */
    rating: number | null
    /** Audio track, applied client-side over loaded rows. */
    lang: string | null
}

const LANGS = new Set(['uzbek', 'russian'])

export function readArchiveFilters(sp: URLSearchParams): ArchiveFilters {
    const base = readBrowseFilters(sp)

    const ratingRaw = Number(sp.get('rating'))
    const rating = Number.isFinite(ratingRaw) && ratingRaw > 0 && ratingRaw <= 10 ? ratingRaw : null

    const langRaw = sp.get('lang')?.trim().toLowerCase() ?? ''
    const lang = LANGS.has(langRaw) ? langRaw : null

    return { ...base, rating, lang }
}

/** True when any axis is carrying a cut. `sort` alone does not count as a filter. */
export function hasCut(f: ArchiveFilters): boolean {
    return (
        f.contentType !== null ||
        f.genre !== null ||
        f.year !== null ||
        f.rating !== null ||
        f.lang !== null
    )
}

/** How many axes are carrying a cut (drives the rail's tab count). */
export function cutCount(f: ArchiveFilters): number {
    return [f.contentType, f.genre, f.year, f.rating, f.lang].filter((v) => v !== null).length
}

/**
 * Href for toggling one axis: sets it, or clears it when it already holds
 * `value`. Every other axis is preserved, so cuts compose.
 */
export function toggleCut(sp: URLSearchParams, key: ArchiveKey, value: string): string {
    const next = new URLSearchParams(sp)
    if (next.get(key) === value) next.delete(key)
    else next.set(key, value)
    const qs = next.toString()
    return qs ? `/?${qs}` : '/'
}

/** Href with one axis removed (the dismiss control on a cut token). */
export function clearCut(sp: URLSearchParams, key: ArchiveKey): string {
    const next = new URLSearchParams(sp)
    next.delete(key)
    const qs = next.toString()
    return qs ? `/?${qs}` : '/'
}

/** Apply the client-side language cut to a page of rows. */
export function applyLanguage(items: CatalogItem[], lang: string | null): CatalogItem[] {
    if (!lang) return items
    return items.filter((item) => item.language?.trim().toLowerCase() === lang)
}
