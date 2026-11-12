/**
 * Playback quality preference + play-URL helper (ADR-013 Faza 1b).
 *
 * The proxy `/v1/play` picks a stream variant from an UNSIGNED `quality` param (it only selects among a title's
 * own authorized variants, so it is safe to set/swap client-side without a new ticket). We persist the user's
 * choice and, on switch, just rewrite the param on the already-signed play URL.
 *
 * AsilMedia-style labels (`480p-2`, `1080p-3`) are shown as `480p · 1-server` within each resolution group.
 */
const KEY = 'tezkino.quality'

/** 'auto' (server default = highest) or a label like '1080p' | '720p' | '480p' | '480p-2'. */
export type Quality = string

const LABEL_RE = /^(\d{3,4})p(?:-(\d+(?:-\d+)*))?$/i

/** True for playable labels (`720p`, `480p-2`). Rejects crawl junk like `src1`. */
export function isQualityLabel(q: string | null | undefined): boolean {
    return Boolean(q && LABEL_RE.test(q.trim()))
}

/** Keep only labels the player / `/v1/play` can select. */
export function playableQualities(
    available: readonly string[] | null | undefined,
): string[] {
    if (!Array.isArray(available)) return []
    return sortQualitiesDesc(available.filter(isQualityLabel))
}

export function readQuality(): Quality {
    try {
        return localStorage.getItem(KEY) || 'auto'
    } catch {
        return 'auto'
    }
}

export function writeQuality(q: Quality): void {
    try {
        localStorage.setItem(KEY, q)
    } catch {
        /* storage disabled — keep the in-memory choice */
    }
}

/**
 * Prefer the stored choice only when this title actually offers that label.
 * Otherwise fall back to `auto` (avoids sticky `src2` / `1080p` from another title).
 */
export function resolveQuality(
    preferred: Quality,
    available: readonly string[] | null | undefined,
): Quality {
    if (!preferred || preferred === 'auto') return 'auto'
    const opts = playableQualities(available)
    if (opts.includes(preferred)) return preferred
    return 'auto'
}

/** Resolution base: `480p-2-2` → `480p`. */
export function qualityBase(q: string): string {
    const m = q.trim().match(LABEL_RE)
    return m ? `${m[1]}p` : q.trim()
}

function qualityRank(q: string): [number, string] {
    const m = q.trim().match(LABEL_RE)
    if (!m) return [-1, q]
    return [parseInt(m[1], 10), q]
}

/** Highest resolution first; stable tie-break by full label. */
export function sortQualitiesDesc(options: readonly string[]): string[] {
    return [...options].sort((a, b) => {
        const [na, sa] = qualityRank(a)
        const [nb, sb] = qualityRank(b)
        if (nb !== na) return nb - na
        return sa.localeCompare(sb)
    })
}

/**
 * Human label for the quality menu.
 * With `options`, server index is 1-based among the same resolution (AsilMedia-style).
 */
export function formatQualityLabel(
    q: Quality,
    options?: readonly string[] | null,
): string {
    if (!q || q === 'auto') return 'Auto'
    const base = qualityBase(q)
    if (!LABEL_RE.test(q)) return q
    if (!options?.length) {
        if (q === base) return base
        const m = q.match(LABEL_RE)
        const tail = m?.[2]
        if (!tail) return base
        const n = tail.split('-').pop()
        return n ? `${base} · ${n}-server` : `${base} · server`
    }
    const peers = sortQualitiesDesc(options.filter((o) => qualityBase(o) === base))
    if (peers.length <= 1) return base
    const idx = peers.indexOf(q)
    if (idx < 0) return base
    return `${base} · ${idx + 1}-server`
}

/**
 * Next sources to try after the current one fails.
 * Same resolution other servers first, then remaining (highest first).
 */
export function fallbackQualityChain(
    current: Quality,
    options: readonly string[] | null | undefined,
): Quality[] {
    const sorted = sortQualitiesDesc(Array.isArray(options) ? options : [])
    if (!sorted.length) return []
    if (!current || current === 'auto') return sorted
    const rest = sorted.filter((q) => q !== current)
    const base = qualityBase(current)
    const same = rest.filter((q) => qualityBase(q) === base)
    const other = rest.filter((q) => qualityBase(q) !== base)
    return [...same, ...other]
}

/** Set (or, for 'auto', remove) the `quality` param on a signed play URL. Quality is unsigned → safe to swap. */
export function withQuality(playUrl: string, q: Quality): string {
    try {
        const u = new URL(playUrl)
        if (q && q !== 'auto') u.searchParams.set('quality', q)
        else u.searchParams.delete('quality')
        return u.toString()
    } catch {
        return playUrl
    }
}
