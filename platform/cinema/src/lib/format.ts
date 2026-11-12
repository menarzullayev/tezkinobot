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

/**
 * Split a catalog `description` into its original-title line and the human synopsis.
 *
 * The ingest prepends a line like "Asl nom: The Black Stallion" (case-insensitive) to
 * the description. We lift that first matching line out as `origTitle` and return the
 * remaining text as `synopsis`; either may be null when absent.
 */
export function splitDescription(desc: string | null): { origTitle: string | null; synopsis: string | null } {
    if (!desc) return { origTitle: null, synopsis: null }
    const lines = desc.split(/\r?\n/)
    let origTitle: string | null = null
    const rest: string[] = []
    for (const line of lines) {
        const match = line.match(/^\s*asl\s*nom\s*[:：]\s*(.+)$/i)
        // Only the FIRST "Asl nom:" line (the ingest-prepended one) is treated as the
        // original title; any later occurrence stays inside the synopsis.
        if (origTitle === null && match) {
            origTitle = match[1]!.trim() || null
        } else {
            rest.push(line)
        }
    }
    const synopsis = rest.join('\n').trim() || null
    return { origTitle, synopsis }
}

/**
 * Split a bilingual synopsis into its Uzbek (Latin) and Russian (Cyrillic) halves.
 *
 * AsilMedia synopses often concatenate a full Uzbek paragraph followed by a Russian one
 * (the Uzbek part uses Latin names, the Russian part is Cyrillic), so the first Cyrillic
 * character marks the boundary. Returns nulls for whichever half is absent (UZ-only /
 * RU-only text stays intact under `uz` / `ru`).
 */
export function splitBilingual(text: string | null): { uz: string | null; ru: string | null } {
    if (!text) return { uz: null, ru: null }
    const i = text.search(/[Ѐ-ӿ]/)
    if (i < 0) return { uz: text.trim() || null, ru: null }
    const uz = text.slice(0, i).trim()
    const ru = text.slice(i).trim()
    return { uz: uz || null, ru: ru || null }
}

/** Human file size from a byte count, e.g. 1_500_000_000 → "1.5 GB", 740_000_000 → "740 MB". */
export function formatFileSize(bytes: number | null): string {
    if (bytes === null || !Number.isFinite(bytes) || bytes <= 0) return ''
    const gb = bytes / 1_000_000_000
    if (gb >= 1) return `${gb.toFixed(1)} GB`
    const mb = bytes / 1_000_000
    if (mb >= 1) return `${Math.round(mb)} MB`
    const kb = bytes / 1000
    if (kb >= 1) return `${Math.round(kb)} KB`
    return `${bytes} B`
}

/**
 * Format a playback position (seconds) as a clock — "M:SS" under an hour, "H:MM:SS" past it.
 * Used by the "Davom ettirdik" resume banner. Non-finite / negative input → "0:00".
 */
export function formatClock(seconds: number): string {
    const total = Number.isFinite(seconds) && seconds > 0 ? Math.floor(seconds) : 0
    const h = Math.floor(total / 3600)
    const m = Math.floor((total % 3600) / 60)
    const s = total % 60
    const ss = String(s).padStart(2, '0')
    if (h > 0) return `${h}:${String(m).padStart(2, '0')}:${ss}`
    return `${m}:${ss}`
}

/**
 * Strip crawl bleed from duration_text ("87 min Aktyorlar Rejissyor …" → "87 min").
 * AsilMedia meta blobs sometimes omit ":" after the next label, so the crawler over-captures.
 */
export function cleanDurationText(raw: string | null | undefined): string | null {
    if (!raw?.trim()) return null
    const head =
        raw.split(
            /\b(?:Aktyorlar|Акт[её]ры|Rejissyor|Режисс[её]р|Janr|Жанр|Yil|Год|Davlat|Страна|Holat|Tarjima)\b/i,
        )[0] ?? raw
    const hours = head.match(/(\d+)\s*(?:soat|час|h)\b/i)
    const min = head.match(/(\d{1,3})\s*(?:min|мин|дақиқа|daq)\b/i)
    if (hours && min) return `${hours[1]} soat ${min[1]} min`
    if (hours) return `${hours[1]} soat`
    if (min) return `${min[1]} min`
    const bare = head.match(/\b(\d{2,3})\b/)
    if (bare) return `${bare[1]} min`
    const cleaned = head.replace(/\s+/g, ' ').trim()
    return cleaned && /\d/.test(cleaned) ? cleaned.slice(0, 32) : null
}

/** Strip DLE/xfgiven junk from episode_badge before showing in Facts. */
export function cleanEpisodeBadge(raw: string | null | undefined): string | null {
    if (!raw?.trim()) return null
    const cleaned = raw
        .replace(/\[xfgiven[^\]]*\]/gi, '')
        .replace(/\[\/?[^\]]+\]/g, '')
        .replace(/\s+/g, ' ')
        .trim()
    return cleaned || null
}

/** Uzbek label for a language code / name, e.g. "uzbek"/"uz" → "O'zbekcha". */
export function languageLabel(code: string): string {
    const key = code.trim().toLowerCase()
    if (!key) return ''
    const MAP: Record<string, string> = {
        uzbek: "O'zbekcha",
        uz: "O'zbekcha",
        uzb: "O'zbekcha",
        "o'zbek": "O'zbekcha",
        russian: 'Ruscha',
        ru: 'Ruscha',
        rus: 'Ruscha',
        english: 'Inglizcha',
        en: 'Inglizcha',
        eng: 'Inglizcha',
    }
    return MAP[key] ?? key.charAt(0).toUpperCase() + key.slice(1)
}
