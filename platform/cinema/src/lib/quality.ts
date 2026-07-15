/**
 * Playback quality preference + play-URL helper (ADR-013 Faza 1b).
 *
 * The proxy `/v1/play` picks a stream variant from an UNSIGNED `quality` param (it only selects among a title's
 * own authorized variants, so it is safe to set/swap client-side without a new ticket). We persist the user's
 * choice and, on switch, just rewrite the param on the already-signed play URL.
 */
const KEY = 'tezkino.quality'

/** 'auto' (server default = highest) or a label like '1080p' | '720p' | '480p'. */
export type Quality = string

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
