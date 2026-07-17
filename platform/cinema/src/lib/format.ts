/**
 * Small presentation helpers shared across the cinema UI.
 */
import type { CatalogContentType } from './api'

const CONTENT_TYPE_LABELS: Record<CatalogContentType, string> = {
    movie: 'Kino',
    series: 'Serial',
    cartoon: 'Multfilm',
}

/** Uzbek, sentence-case label for a content type. */
export function contentTypeLabel(type: CatalogContentType): string {
    return CONTENT_TYPE_LABELS[type] ?? type
}

/** Format a 0–10 rating to one decimal, or an em dash when absent. */
export function formatRating(rating: number | null): string {
    if (rating === null || Number.isNaN(rating)) return '—'
    return rating.toFixed(1)
}

/** Compact views count, e.g. 12 400 → "12.4K". */
export function formatViews(views: number): string {
    if (views < 1000) return String(views)
    if (views < 1_000_000) return `${(views / 1000).toFixed(views < 10_000 ? 1 : 0)}K`
    return `${(views / 1_000_000).toFixed(1)}M`
}

/**
 * Build a meta line like "2024 · Drama · Turkiya" from the pieces present,
 * dropping any missing parts.
 */
export function metaLine(parts: Array<string | number | null | undefined>): string {
    return parts
        .filter((p): p is string | number => p !== null && p !== undefined && p !== '')
        .join(' · ')
}

/** Deterministic hue (0–360) derived from a string, for placeholder posters. */
export function hueFromString(input: string): number {
    let hash = 0
    for (let i = 0; i < input.length; i++) {
        hash = (hash * 31 + input.charCodeAt(i)) % 360
    }
    return Math.abs(hash)
}

/** First visible character of a title, upper-cased, for placeholder posters. */
export function posterInitial(title: string): string {
    const trimmed = title.trim()
    return trimmed ? trimmed[0]!.toUpperCase() : '?'
}
