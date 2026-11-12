import {
    forwardRef,
    useEffect,
    useImperativeHandle,
    useMemo,
    useRef,
    useState,
    type CSSProperties,
    type SyntheticEvent,
} from 'react'
import type Hls from 'hls.js'
import { useCreateTicket } from '../../../lib/api'
import type { TicketError } from '../../../lib/api'
import { formatClock } from '../../../lib/format'
import { EV, track } from '../../../lib/analytics'
import { gateActions, gateMessage } from '../../../lib/gate'
import TelegramLogin from '../../../components/TelegramLogin'
import ProMediaChrome from './player/ProMediaChrome'
import QualityMenu from './player/QualityMenu'
import { attachMediaSource, destroyHls } from '../../../lib/hls'
import {
    fallbackQualityChain,
    formatQualityLabel,
    playableQualities,
    readQuality,
    resolveQuality,
    withQuality,
    writeQuality,
    type Quality,
} from '../../../lib/quality'
import { getResume, resumeSeekTarget } from '../../../lib/resume'
import {
    exitFullscreen,
    hapticImpact,
    hapticNotify,
    openTelegramLink,
    requestFullscreen,
    setClosingConfirmation,
} from '../../../lib/telegram'

/** ADR-016: after a rate-limited (429) verify, keep the button disabled for this cooldown. */
const VERIFY_COOLDOWN_MS = 6000
/** §18.5 (b): fallback if the preview ticket omits previewSeconds. */
const DEFAULT_PREVIEW_SECONDS = 20

interface WatchPlayerProps {
    /** Catalog item id (resume key). Used to restore the stored watch position on initial open. */
    titleId?: number
    /** Opaque id passed to POST /v1/ticket. Null until the backend flags the title. */
    watchId: string | null
    /** Backend watch-boundary flag; only an enabled play button when true. */
    isWatchable: boolean
    /** Per-title gradient tone used as the idle 16:9 backdrop (presentation only). */
    tone?: string
    /** Optional real poster used as the idle backdrop when present (presentation only). */
    posterUrl?: string | null
    /** Report playback position for the Continue list (presentation-only; not part of the gate). */
    onProgress?: (position: number, duration: number) => void
    /** Proxy quality labels (highest first) for the selector; absent/empty → no selector shown. */
    availableQualities?: string[] | null
    /**
     * Treat the signed play URL as HLS (hls.js), even when the path is `/v1/play` (302 → .m3u8).
     * Use for live / proxy HLS titles such as ZO'R TV.
     */
    forceHls?: boolean
    /** Auto-start the gated ticket request once mounted (live TV surface). */
    autoPlay?: boolean
    /** inline = detail embed; immersive = full-bleed `/watch/:id` stage. */
    layout?: 'inline' | 'immersive'
    /** Shown in the immersive top chrome while playing. */
    title?: string | null
    /** Immersive close / leave (navigate back to title). */
    onClose?: () => void
}

/** Imperative handle so the hero CTA / episode rows can start the SAME gated request. */
export interface WatchPlayerHandle {
    play: () => void
}

/**
 * Honest, gate-safe copy for an <video> playback error. Dead/unreachable CDNs often surface as
 * NETWORK or SRC_NOT_SUPPORTED — say the *source* is down, not "wrong format". True decode failures
 * may still nudge toward another quality. NEVER an external handoff (VLC / direct download) — that
 * would bypass the ticket gate (Constitution Rule 5).
 */
function mediaErrorMessage(code: number | undefined, hasQualities: boolean): { title: string; note: string; canRetry: boolean } {
    if (code === MediaError.MEDIA_ERR_NETWORK) {
        return {
            title: 'Video manbasi ishlamayapti',
            note: hasQualities
                ? 'Barcha serverlar sinab ko‘rildi. Boshqa sifatni tanlang yoki keyinroq qayting.'
                : 'Filmning CDN manbasiga ulanib bo‘lmadi. Keyinroq qaytib ko‘ring.',
            canRetry: true,
        }
    }
    if (code === MediaError.MEDIA_ERR_SRC_NOT_SUPPORTED) {
        // NXDOMAIN / empty body / trailer-only / mixed-content — not a codec choice problem.
        return {
            title: 'Video ochilmadi',
            note: hasQualities
                ? 'Mavjud manbalar ishlamadi. Menyudan boshqa sifatni tanlang.'
                : 'Bu kontent uchun ishlaydigan video manba topilmadi.',
            canRetry: false,
        }
    }
    if (code === MediaError.MEDIA_ERR_DECODE) {
        return hasQualities
            ? { title: 'Bu format brauzerda ochilmadi', note: 'Menyudan boshqa server yoki sifatni tanlang.', canRetry: false }
            : { title: 'Bu format brauzerda ochilmadi', note: 'Birozdan so‘ng qayta urinib ko‘ring.', canRetry: true }
    }
    return {
        title: 'Video yuklanmadi',
        note: hasQualities
            ? 'Barcha manbalar sinab ko‘rildi. Aloqani tekshiring yoki boshqa sifatni tanlang.'
            : 'Aloqani tekshiring va qayta urinib ko‘ring.',
        canRetry: true,
    }
}

/**
 * Gate / error panel shown when a ticket request fails.
 *
 * ADR-016: a `join_channel` gate is a finished funnel step — "📢 Kanalga qo'shil" opens the
 * channel (deep-link from the 403's `channel_url`; hidden if the backend didn't supply one)
 * and "✅ Tekshirish" re-requests the ticket, which re-checks membership live. `pending`
 * (request in-flight) and `cooling` (post-429 cooldown) both debounce the verify button so a
 * viewer can't spam the shared circuit breaker.
 */
function WatchGate({
    error,
    cooling,
    pending,
    onVerify,
    onJoin,
}: {
    error: TicketError
    cooling: boolean
    pending: boolean
    onVerify: () => void
    onJoin: (url: string) => void
}) {
    const { title, note } = gateMessage(error)
    const actions = gateActions(error)
    const verifyDisabled = pending || cooling

    // ADR-021: the gate is the funnel's decisive moment — pair this with the server-side `gate.denied` to see
    // both what the backend decided AND what the viewer actually saw. Keyed on the outcome, not on render, so
    // a re-render (cooldown tick, pending flip) does not inflate the count.
    useEffect(() => {
        track(EV.gateShown, { reason: error.requiredAction ?? 'unknown', status: error.status })
    }, [error.requiredAction, error.status])

    return (
        <div className="watch-gate" role="alert" aria-busy={pending}>
            <p className="watch-gate__title">{title}</p>
            {note && <p className="watch-gate__note">{note}</p>}
            {cooling && error.status !== 429 && <p className="watch-gate__hint">Biroz kuting…</p>}
            {(actions.joinUrl || actions.openUrl || actions.canRetry) && (
                <div className="watch-gate__actions">
                    {/* ADR-023 #5/#10: sold gate slots — the viewer must join EVERY channel shown. Rendering
                        the whole set lets them clear it in one pass; falling back to `joinUrl` alone keeps the
                        single-own-channel gate exactly as it was. Without this the viewer only ever sees one
                        button, and once slots are sold that button is not what the gate actually checks. */}
                    {actions.joinChannels.length > 0
                        ? actions.joinChannels.map((c) => (
                              <button
                                  key={c.url}
                                  type="button"
                                  className="btn btn--primary"
                                  onClick={() => onJoin(c.url)}
                              >
                                  📢 {c.title}
                              </button>
                          ))
                        : actions.joinUrl && (
                              <button
                                  type="button"
                                  className="btn btn--primary"
                                  onClick={() => onJoin(actions.joinUrl!)}
                              >
                                  📢 Kanalga qo'shil
                              </button>
                          )}
                    {/* ADR-025: the browser can now acquire an identity in place. The widget is the primary
                        action on a LOGIN gate; on success we immediately re-run the ticket, so the viewer
                        goes from deny to playing without leaving the page. Opening the bot stays available
                        below as the fallback for anyone who would rather watch in Telegram. */}
                    {actions.loginBotUsername && (
                        <TelegramLogin
                            botUsername={actions.loginBotUsername}
                            onSuccess={() => {
                                track(EV.gateCtaClicked, { reason: 'login_widget' })
                                onVerify()
                            }}
                        />
                    )}
                    {/* Fallback / "watch in Telegram instead". Reuses onJoin — it is just "open this t.me
                        link" in both cases. */}
                    {actions.openUrl && (
                        <button
                            type="button"
                            className="btn btn--primary"
                            onClick={() => {
                                // The one conversion this dead end can produce: browser → Telegram.
                                track(EV.gateCtaClicked, { reason: error.requiredAction ?? 'unknown' })
                                onJoin(actions.openUrl!)
                            }}
                        >
                            💬 Telegram'da ochish
                        </button>
                    )}
                    {actions.canRetry && (
                        <button
                            type="button"
                            className="btn btn--ghost"
                            onClick={onVerify}
                            disabled={verifyDisabled}
                        >
                            {pending ? actions.verifyBusyLabel : actions.verifyLabel}
                        </button>
                    )}
                </div>
            )}
        </div>
    )
}

/**
 * Dark 16:9 inline player for the immersive title screen.
 *
 * §18.5 (b) preview → gate → full: try a full ticket; on 403 gate mint a short ungated
 * preview, play ~N seconds, then show WatchGate; verify re-requests a full ticket.
 * FREE_PUBLIC / already-entitled skip the preview. Full playback still requires entitlement
 * (Rule 5); preview is a server-signed short peek (`preview=1` HMAC), not a bypass.
 */
const WatchPlayer = forwardRef<WatchPlayerHandle, WatchPlayerProps>(function WatchPlayer(
    {
        titleId,
        watchId,
        isWatchable,
        tone,
        posterUrl,
        onProgress,
        availableQualities,
        forceHls = false,
        autoPlay = false,
        layout = 'inline',
        title = null,
        onClose,
    },
    ref,
) {
    const ticket = useCreateTicket()
    const [playing, setPlaying] = useState(false)
    const [quality, setQuality] = useState<Quality>(() =>
        resolveQuality(readQuality(), availableQualities),
    )
    const [resumedAt, setResumedAt] = useState<number | null>(null) // seconds → "Davom ettirdik" banner
    const [mediaErrCode, setMediaErrCode] = useState<number | null>(null) // <video> error → fallback panel
    const [blockedFootball, setBlockedFootball] = useState(false)
    // Persisted gate/error: kept across a verify-in-flight AND a transient 429 so the join
    // affordance (channel link + "Tekshirish") doesn't flicker away mid-loop (ADR-016).
    const [gate, setGate] = useState<TicketError | null>(null)
    const [cooling, setCooling] = useState(false) // post-429 verify cooldown (disables the button briefly)
    /** §18.5: true while the current playUrl is an ungated preview ticket. */
    const [previewMode, setPreviewMode] = useState(false)
    const [buffering, setBuffering] = useState(false)
    const previewLimit = useRef(DEFAULT_PREVIEW_SECONDS)
    const lastReport = useRef(0)
    const videoRef = useRef<HTMLVideoElement>(null)
    const hlsRef = useRef<Hls | null>(null)
    const resumeAt = useRef(0) // seconds to seek to after a quality switch reloads the <video>
    const didInitialSeek = useRef(false) // guard: restore the stored position once per play session
    /** Labels already tried this session after a media error (avoids loops). */
    const failedQualities = useRef<Set<string>>(new Set())
    const [fallbackNote, setFallbackNote] = useState<string | null>(null)
    const qualityOptions = useMemo(
        () => playableQualities(availableQualities),
        [availableQualities],
    )
    const hasQualities = qualityOptions.length > 1
    const autoPlayTried = useRef(false)
    const immersive = layout === 'immersive'

    // Drop sticky junk labels (e.g. src1 / src2) when this title has no playable qualities.
    useEffect(() => {
        failedQualities.current.clear()
        setFallbackNote(null)
        setQuality((q) => resolveQuality(q, qualityOptions))
    }, [availableQualities, qualityOptions])

    // Auto-dismiss the "Davom ettirdik" banner after a few seconds (fade handled in CSS;
    // the global prefers-reduced-motion rule neutralizes the animation).
    useEffect(() => {
        if (resumedAt == null) return
        const t = window.setTimeout(() => setResumedAt(null), 2800)
        return () => window.clearTimeout(t)
    }, [resumedAt])

    // Post-429 cooldown: re-enable the verify button after a short wait (client-side debounce
    // that mirrors the backend per-user rate-limit protecting the shared circuit breaker).
    useEffect(() => {
        if (!cooling) return
        const t = window.setTimeout(() => setCooling(false), VERIFY_COOLDOWN_MS)
        return () => window.clearTimeout(t)
    }, [cooling])

    // Report position at most every ~5s while playing, and immediately on pause/end.
    const report = (v: HTMLVideoElement) => {
        if (onProgress && Number.isFinite(v.currentTime)) {
            onProgress(v.currentTime, Number.isFinite(v.duration) ? v.duration : 0)
        }
    }
    const endPreviewAndShowGate = () => {
        track(EV.previewEnded, { seconds: previewLimit.current })
        destroyHls(hlsRef.current)
        hlsRef.current = null
        if (videoRef.current) {
            videoRef.current.pause()
            videoRef.current.removeAttribute('src')
            videoRef.current.load()
        }
        exitFullscreen()
        setClosingConfirmation(false)
        setPlaying(false)
        setPreviewMode(false)
        // `gate` was stashed when the full ticket 403'd — keep it visible.
    }
    const onTime = (e: SyntheticEvent<HTMLVideoElement>) => {
        const v = e.currentTarget
        if (previewMode && v.currentTime >= previewLimit.current) {
            endPreviewAndShowGate()
            return
        }
        if (v.currentTime - lastReport.current >= 5) {
            lastReport.current = v.currentTime
            report(v)
        }
    }
    const onFlush = (e: SyntheticEvent<HTMLVideoElement>) => report(e.currentTarget)

    const beginFullPlayback = () => {
        didInitialSeek.current = false
        resumeAt.current = 0
        setResumedAt(null)
        setMediaErrCode(null)
        setGate(null)
        setCooling(false)
        setBlockedFootball(false)
        setPreviewMode(false)
        setPlaying(true)
        requestFullscreen()
        setClosingConfirmation(true)
    }

    const beginPreviewPlayback = (seconds: number) => {
        previewLimit.current = seconds > 0 ? seconds : DEFAULT_PREVIEW_SECONDS
        didInitialSeek.current = true // never resume-seek into a gated film during the peek
        resumeAt.current = 0
        setResumedAt(null)
        setMediaErrCode(null)
        setCooling(false)
        setBlockedFootball(false)
        setPreviewMode(true)
        setPlaying(true)
        track(EV.previewStarted, { seconds: previewLimit.current })
        requestFullscreen()
        setClosingConfirmation(true)
    }

    // Request a signed ticket, then play on success. On a gate 403, mint a short preview first (§18.5 b).
    const requestTicket = () => {
        // Client-side debounce: never fire a second request while one is in flight or during
        // the post-429 cooldown (avoid spamming the shared circuit breaker, ADR-016).
        if (!watchId || ticket.isPending || cooling) return
        hapticImpact('medium')
        ticket.mutate(
            { id: watchId, quality: quality === 'auto' ? undefined : quality },
            {
                onSuccess: () => {
                    beginFullPlayback()
                },
                onError: (err) => {
                    hapticNotify('error')
                    if (err.status === 429) {
                        // Rate-limited: cool the verify button down but KEEP the current gate
                        // panel (e.g. the join gate) so the viewer doesn't lose their place.
                        setCooling(true)
                        setGate((prev) => prev ?? err)
                        return
                    }
                    // §18.5 (b): entitlement deny → short preview, then show this same gate.
                    const gated =
                        err.status === 403 &&
                        (err.requiredAction === 'login' ||
                            err.requiredAction === 'join_channel' ||
                            err.requiredAction === 'premium_required' ||
                            err.requiredAction === 'purchase_required')
                    if (gated && !previewMode) {
                        setGate(err)
                        ticket.mutate(
                            {
                                id: watchId,
                                quality: quality === 'auto' ? undefined : quality,
                                preview: true,
                            },
                            {
                                onSuccess: (data) => {
                                    beginPreviewPlayback(data.previewSeconds ?? DEFAULT_PREVIEW_SECONDS)
                                },
                                onError: () => {
                                    // Preview mint failed — still show the original gate.
                                    setPlaying(false)
                                    setPreviewMode(false)
                                },
                            },
                        )
                        return
                    }
                    setGate(err)
                },
            },
        )
    }

    // "📢 Kanalga qo'shil": open the channel (inside Telegram via the SDK when available).
    const openChannel = (url: string) => {
        hapticImpact('light')
        openTelegramLink(url)
    }

    // Leave the player: undo the Telegram fullscreen + closing guard.
    const stopPlaying = () => {
        destroyHls(hlsRef.current)
        hlsRef.current = null
        if (videoRef.current) {
            videoRef.current.removeAttribute('src')
            videoRef.current.load()
        }
        exitFullscreen()
        setClosingConfirmation(false)
        setPlaying(false)
        setGate(null)
        setCooling(false)
        setBlockedFootball(false)
        setPreviewMode(false)
        setBuffering(false)
        ticket.reset()
        if (immersive) onClose?.()
    }

    // Switch quality WITHOUT a new ticket: quality is an unsigned selector, so we rewrite the param on the
    // already-signed play URL and seek back to where the viewer was.
    // `persist: false` = silent auto-fallback (do not sticky-write a broken preference).
    const changeQuality = (q: Quality, opts?: { persist?: boolean }) => {
        if (q === quality) return
        const persist = opts?.persist !== false
        resumeAt.current = videoRef.current?.currentTime ?? 0
        setResumedAt(null) // don't let the resume banner linger across a quality switch
        setMediaErrCode(null) // the new source may decode where the old one failed
        setBlockedFootball(false)
        setQuality(q)
        if (persist) {
            writeQuality(q)
            failedQualities.current.clear()
            setFallbackNote(null)
        }
    }
    const onLoadedMetadata = (e: SyntheticEvent<HTMLVideoElement>) => {
        const v = e.currentTarget
        setMediaErrCode(null) // metadata loaded → the current source is playable
        failedQualities.current.clear()
        // Keep a short "switched server" toast, then clear.
        window.setTimeout(() => setFallbackNote(null), 2200)
        // Live HLS: skip VOD resume seek (duration is often infinite / unstable).
        if (forceHls) {
            didInitialSeek.current = true
            resumeAt.current = 0
            return
        }
        // Quality-switch reprise wins: seek back to the pre-switch position, silently (no banner).
        if (resumeAt.current > 0) {
            v.currentTime = resumeAt.current
            resumeAt.current = 0
            didInitialSeek.current = true
            return
        }
        // Initial open only: restore the stored resume position once, and flag the banner.
        if (didInitialSeek.current) return
        didInitialSeek.current = true
        if (titleId == null) return
        const target = resumeSeekTarget(getResume(titleId)?.position, v.duration)
        if (target != null) {
            v.currentTime = target
            setResumedAt(target)
        }
    }

    // <video> playback failed → try next live quality/server, then show gate-safe panel (Rule 5).
    // Each label is tried at most once (failedQualities) — no infinite quality loop.
    const onVideoError = (e: SyntheticEvent<HTMLVideoElement>) => {
        const code = e.currentTarget.error?.code ?? 0
        failedQualities.current.add(quality)
        // `auto` and a sole listed quality usually hit the same default CDN URL — skip the duplicate fetch.
        if (quality === 'auto' && qualityOptions.length === 1) {
            failedQualities.current.add(qualityOptions[0])
        }
        const chain = fallbackQualityChain(quality, qualityOptions)
        const next = chain.find((q) => !failedQualities.current.has(q))
        if (next) {
            setFallbackNote(`Boshqa server: ${formatQualityLabel(next, qualityOptions)}`)
            changeQuality(next, { persist: false })
            return
        }
        hapticNotify('error')
        setFallbackNote(null)
        setBuffering(false)
        setMediaErrCode(code || MediaError.MEDIA_ERR_SRC_NOT_SUPPORTED)
    }
    // Retry a transient failure: clear the panel and re-attach the signed source.
    const retryVideo = () => {
        failedQualities.current.clear()
        setMediaErrCode(null)
        setBlockedFootball(false)
        setFallbackNote(null)
        // Re-run the attach effect by toggling a no-op via remount of source — quality state already drives it.
        if (videoRef.current && ticket.data) {
            destroyHls(hlsRef.current)
            hlsRef.current = null
            const src = withQuality(ticket.data.playUrl, quality)
            const result = attachMediaSource(videoRef.current, src, {
                forceHls,
                onBlocked: setBlockedFootball,
            })
            hlsRef.current = result.hls
            void videoRef.current.play().catch(() => {})
        }
    }

    // Attach HLS / progressive source whenever the signed play URL or quality changes.
    useEffect(() => {
        if (!playing || !ticket.data) return
        const video = videoRef.current
        if (!video) return
        destroyHls(hlsRef.current)
        hlsRef.current = null
        const src = withQuality(ticket.data.playUrl, quality)
        const result = attachMediaSource(video, src, {
            forceHls,
            onBlocked: setBlockedFootball,
        })
        hlsRef.current = result.hls
        void video.play().catch(() => {})
        return () => {
            destroyHls(hlsRef.current)
            hlsRef.current = null
        }
    }, [playing, ticket.data, quality, forceHls])

    // Live surface: request a ticket once when watchable (still gated — Constitution Rule 5).
    useEffect(() => {
        if (!autoPlay || autoPlayTried.current) return
        if (!isWatchable || !watchId) return
        autoPlayTried.current = true
        requestTicket()
        // eslint-disable-next-line react-hooks/exhaustive-deps -- fire once on mount when ready
    }, [autoPlay, isWatchable, watchId])

    // Hero "Onlayn ko'rish" + episode rows drive playback through the same gated request.
    useImperativeHandle(ref, () => ({
        play: () => {
            if (isWatchable && watchId) requestTicket()
        },
    }))

    const backdrop: CSSProperties = { background: tone ?? '#000' }
    const rootClass = `wplayer${immersive ? ' wplayer--immersive' : ''}`

    // Not yet watchable (or no watch id) → coming-soon. Also the default until the backend
    // ships `is_watchable` / `watch_id`, so plain-browser behavior is unchanged.
    if (!isWatchable || !watchId) {
        return (
            <div className={rootClass}>
                {immersive && onClose && (
                    <header className="pro-chrome__stage-head">
                        {title && <span className="pro-chrome__title">{title}</span>}
                        <button type="button" className="pro-chrome__close" onClick={onClose}>
                            Yopish
                        </button>
                    </header>
                )}
                <div className="wplayer__frame" style={backdrop}>
                    {posterUrl && (
                        <>
                            <img className="wplayer__poster wplayer__poster--bg" src={posterUrl} alt="" aria-hidden="true" />
                            <img className="wplayer__poster wplayer__poster--fg" src={posterUrl} alt="" />
                        </>
                    )}
                    <div className="wplayer__shade" aria-hidden="true" />
                    <div className="wplayer__soon">
                        <div className="wplayer__soon-panel">
                            <span className="wplayer__soon-badge">Tez orada</span>
                            <p className="wplayer__soon-note">Tomosha tez orada shu yerda ochiladi.</p>
                        </div>
                    </div>
                </div>
            </div>
        )
    }

    // Ticket resolved → branded media-chrome (no native controls). Range seek via /v1/play.
    if (playing && ticket.data) {
        const errMsg = mediaErrCode != null ? mediaErrorMessage(mediaErrCode, hasQualities) : null
        // Immersive title/close live in `pro-chrome__stage-head` (outside autohide).
        const chromeTopBar = immersive ? null : (
            <>
                <div className="pro-chrome__top-left">
                    {previewMode && <span className="pro-chrome__preview">Preview</span>}
                    {title && <span className="pro-chrome__title">{title}</span>}
                </div>
                <button type="button" className="pro-chrome__close" onClick={stopPlaying}>
                    Yopish
                </button>
            </>
        )
        return (
            <div className={rootClass}>
                {immersive && (
                    <header className="pro-chrome__stage-head">
                        <div className="pro-chrome__top-left">
                            {previewMode && <span className="pro-chrome__preview">Preview</span>}
                            {title && <span className="pro-chrome__title">{title}</span>}
                        </div>
                        <button type="button" className="pro-chrome__close" onClick={stopPlaying}>
                            Yopish
                        </button>
                    </header>
                )}
                <div className="wplayer__frame wplayer__frame--pro">
                    <ProMediaChrome
                        videoRef={videoRef}
                        videoProps={{
                            onLoadedMetadata: onLoadedMetadata,
                            onTimeUpdate: onTime,
                            onPause: onFlush,
                            onEnded: onFlush,
                            onError: onVideoError,
                            onWaiting: () => setBuffering(true),
                            onPlaying: () => setBuffering(false),
                            onCanPlay: () => setBuffering(false),
                        }}
                        topBar={chromeTopBar}
                        trailingControls={
                            qualityOptions.length > 0 ? (
                                <QualityMenu
                                    quality={quality}
                                    options={qualityOptions}
                                    onChange={changeQuality}
                                />
                            ) : null
                        }
                        overlays={
                            <>
                                {buffering && mediaErrCode == null && (
                                    <div className="pro-chrome__buffer" aria-live="polite">
                                        {fallbackNote ?? 'Yuklanmoqda…'}
                                    </div>
                                )}
                                {!buffering && fallbackNote && mediaErrCode == null && (
                                    <div className="pro-chrome__buffer" aria-live="polite">
                                        {fallbackNote}
                                    </div>
                                )}
                                {blockedFootball && (
                                    <div className="wplayer__blocked" role="status">
                                        <strong>Efir yopiq</strong>
                                        <span>
                                            CDN futbol huquqi sabab vaqtincha blocked-football slate ko‘rsatmoqda.
                                        </span>
                                    </div>
                                )}
                                {resumedAt != null && mediaErrCode == null && (
                                    <div className="resume-banner" role="status">
                                        Davom ettirdik — {formatClock(resumedAt)}
                                    </div>
                                )}
                                {errMsg && (
                                    <div className="wplayer__fallback" role="alert">
                                        <p className="wplayer__fallback-title">{errMsg.title}</p>
                                        <p className="wplayer__fallback-note">{errMsg.note}</p>
                                        {errMsg.canRetry && (
                                            <button type="button" className="btn btn--ghost" onClick={retryVideo}>
                                                Qayta urinish
                                            </button>
                                        )}
                                    </div>
                                )}
                            </>
                        }
                    />
                </div>
            </div>
        )
    }

    return (
        <div className={rootClass}>
            {immersive && onClose && (
                <header className="pro-chrome__stage-head">
                    {title && <span className="pro-chrome__title">{title}</span>}
                    <button type="button" className="pro-chrome__close" onClick={onClose}>
                        Yopish
                    </button>
                </header>
            )}
            <div className="wplayer__frame" style={backdrop}>
                {posterUrl && (
                    <>
                        <img className="wplayer__poster wplayer__poster--bg" src={posterUrl} alt="" aria-hidden="true" />
                        <img className="wplayer__poster wplayer__poster--fg" src={posterUrl} alt="" />
                    </>
                )}
                <div className="wplayer__glow" aria-hidden="true" />
                <div className="wplayer__shade" aria-hidden="true" />
                <button
                    className="wplayer__play glass glass--bevel"
                    data-glass
                    onClick={requestTicket}
                    disabled={ticket.isPending}
                    aria-label="Onlayn ko'rish"
                >
                    {ticket.isPending ? (
                        <span className="wplayer__spinner" aria-hidden="true" />
                    ) : (
                        <svg width="30" height="30" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                            <path d="M8 5.14v13.72L19 12z" />
                        </svg>
                    )}
                </button>
                <span className="wplayer__hint">
                    {ticket.isPending ? 'Yuklanmoqda…' : 'Onlayn ko‘rish'}
                </span>
            </div>
            {gate && (
                <WatchGate
                    error={gate}
                    cooling={cooling}
                    pending={ticket.isPending}
                    onVerify={requestTicket}
                    onJoin={openChannel}
                />
            )}
        </div>
    )
})

export default WatchPlayer
