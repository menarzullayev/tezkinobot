/**
 * HLS helpers for WatchPlayer (proxy m3u8 via /v1/play 302).
 *
 * Chrome/Firefox need hls.js; Safari can often play HLS natively.
 */

import Hls from 'hls.js'

/** True when the URL path looks like an HLS playlist (before or after redirect). */
export function isHlsUrl(url: string | null | undefined): boolean {
    if (!url) return false
    try {
        const path = new URL(url, 'https://local.invalid').pathname.toLowerCase()
        return path.endsWith('.m3u8')
    } catch {
        return /\.m3u8(\?|#|$)/i.test(url)
    }
}

export function isBlockedFootballUrl(url: string | null | undefined): boolean {
    return /blocked-football/i.test(url || '')
}

export type HlsAttachResult = {
    hls: Hls | null
    /** Native Safari path used instead of hls.js */
    native: boolean
}

export type AttachOptions = {
    onBlocked?: (blocked: boolean) => void
    /** When true, treat `src` as HLS even if the path is not `.m3u8` (e.g. signed `/v1/play` that 302s). */
    forceHls?: boolean
}

/**
 * Attach an HLS (or progressive) source to a video element.
 * Caller must destroy any previous Hls instance before calling.
 */
export function attachMediaSource(
    video: HTMLVideoElement,
    src: string,
    options: AttachOptions = {},
): HlsAttachResult {
    const { onBlocked, forceHls = false } = options
    const markBlocked = (u: string) => {
        onBlocked?.(isBlockedFootballUrl(u))
    }

    const useHls = forceHls || isHlsUrl(src)

    if (!useHls) {
        video.src = src
        return { hls: null, native: true }
    }

    if (Hls.isSupported()) {
        const hls = new Hls({
            enableWorker: true,
            lowLatencyMode: false,
            backBufferLength: 30,
        })
        hls.loadSource(src)
        hls.attachMedia(video)
        hls.on(Hls.Events.MANIFEST_LOADED, (_e, data) => {
            markBlocked(data?.url || '')
        })
        hls.on(Hls.Events.LEVEL_LOADED, (_e, data) => {
            const u =
                (data as { networkDetails?: { responseURL?: string } })?.networkDetails?.responseURL ||
                data?.details?.url ||
                ''
            markBlocked(u)
        })
        // Cap fatal recoveries — unbounded startLoad() looked like an infinite spinner loop.
        let fatalNetworkTries = 0
        let fatalMediaTries = 0
        const MAX_FATAL = 2
        hls.on(Hls.Events.ERROR, (_e, data) => {
            if (!data.fatal) return
            if (data.type === Hls.ErrorTypes.NETWORK_ERROR && fatalNetworkTries < MAX_FATAL) {
                fatalNetworkTries += 1
                hls.startLoad()
                return
            }
            if (data.type === Hls.ErrorTypes.MEDIA_ERROR && fatalMediaTries < MAX_FATAL) {
                fatalMediaTries += 1
                hls.recoverMediaError()
                return
            }
            hls.destroy()
            try {
                video.dispatchEvent(new Event('error'))
            } catch {
                /* ignore */
            }
        })
        return { hls, native: false }
    }

    if (video.canPlayType('application/vnd.apple.mpegurl')) {
        video.src = src
        markBlocked(src)
        return { hls: null, native: true }
    }

    video.src = src
    markBlocked(src)
    return { hls: null, native: true }
}

export function destroyHls(hls: Hls | null | undefined): void {
    if (hls) {
        hls.destroy()
    }
}
