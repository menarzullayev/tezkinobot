/**
 * Home browse filters live in the URL query so they are shareable and the sidebar,
 * year chips and genre grid all stay in sync. Filters combine (type + genre + year)
 * and each control toggles just its own key while preserving the others.
 */
import type { CatalogContentType } from './api'

export interface BrowseFilters {
    contentType: CatalogContentType | null
    genre: string | null
    year: number | null
}

const CONTENT_TYPES: CatalogContentType[] = ['movie', 'series', 'cartoon']

export function readBrowseFilters(sp: URLSearchParams): BrowseFilters {
    const rawType = sp.get('type')
    const contentType = CONTENT_TYPES.includes(rawType as CatalogContentType)
        ? (rawType as CatalogContentType)
        : null
    const genre = sp.get('genre')?.trim() || null
    const yearRaw = sp.get('year')
    const yearNum = yearRaw ? Number(yearRaw) : NaN
    const year = Number.isInteger(yearNum) ? yearNum : null
    return { contentType, genre, year }
}

export function hasActiveFilter(f: BrowseFilters): boolean {
    return f.contentType !== null || f.genre !== null || f.year !== null
}

/**
 * Return the `/?…` href for toggling one filter key: sets it, or removes it when it
 * already holds `value` (toggle off). Other keys are preserved.
 */
export function toggleHref(sp: URLSearchParams, key: 'type' | 'genre' | 'year', value: string): string {
    const next = new URLSearchParams(sp)
    if (next.get(key) === value) {
        next.delete(key)
    } else {
        next.set(key, value)
    }
    const qs = next.toString()
    return qs ? `/?${qs}` : '/'
}
