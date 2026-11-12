import { forwardRef, useEffect, useImperativeHandle, useRef, useState, type SyntheticEvent } from 'react'
import type Hls from 'hls.js'
import { useCreateTicket } from '../../../lib/api'
import type { TicketError } from '../../../lib/api'
import { formatClock } from '../../../lib/format'
import { EV, track } from '../../../lib/analytics'
import { gateActions, gateMessage } from '../../../lib/gate'
import TelegramLogin from '../../../components/TelegramLogin'
import { attachMediaSource, destroyHls } from '../../../lib/hls'
import { readQuality, withQuality, writeQuality, type Quality } from '../../../lib/quality'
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
}

/** Imperative handle so the hero CTA / episode rows can start the SAME gated request. */
export interface WatchPlayerHandle {
    play: () => void
}

/**
 * Honest, gate-safe copy for an <video> playback error. Codec/format failures nudge the viewer
 * toward another quality (the only in-app remedy); transient failures offer a retry. NEVER an
 * external handoff (VLC / direct download) — that would bypass the ticket gate (Constitution Rule 5).
 */
function mediaErrorMessage(code: number | undefined, hasQualities: boolean): { title: string; note: string; canRetry: boolean } {
    const decodeLike =
        code === MediaError.MEDIA_ERR_DECODE || code === MediaError.MEDIA_ERR_SRC_NOT_SUPPORTED
    if (decodeLike) {
        return hasQualities
            ? { title: 'Bu format brauzerda ochilmadi', note: 'Yuqoridagi menyudan boshqa sifatni tanlang.', canRetry: false }
            : { title: 'Bu format brauzerda ochilmadi', note: "Birozdan so'ng qayta urinib ko'ring.", canRetry: true }
    }
    return { title: 'Videoni yuklab bo‘lmadi', note: "Aloqani tekshiring va qayta urinib ko'ring.", canRetry: true }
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
 * When the title is watchable, pressing play requests a signed ticket (POST /v1/ticket)
 * and, on success, plays the HMAC Range stream in a native <video>. A 403 renders the
 * entitlement gate (login / join_channel / premium_required / purchase_required); other
 * failures render an error. When the title is not watchable it stays a clear "Tez orada".
 *
 * The gate ALWAYS happens before playback (Constitution Rule 5): both the visible play
 * button and the imperative `play()` handle funnel through the same gated `requestTicket`.
 * Only the presentation is dark-restyled here — the entitlement/ticket logic is unchanged.
 */
const WatchPlayer = forwardRef<WatchPlayerHandle, WatchPlayerProps>(function WatchPlayer(
    { titleId, watchId, isWatchable, tone, posterUrl, onProgress, availableQualities, forceHls = false, autoPlay = false },
    ref,
) {
    const ticket = useCreateTicket()
    const [playing, setPlaying] = useState(false)
    const [quality, setQuality] = useState<Quality>(readQuality)
    const [resumedAt, setResumedAt] = useState<number | null>(null) // seconds → "Davom ettirdik" banner
    const [mediaErrCode, setMediaErrCode] = useState<number | null>(null) // <video> error → fallback panel
    const [blockedFootball, setBlockedFootball] = useState(false)
    // Persisted gate/error: kept across a verify-in-flight AND a transient 429 so the join
    // affordance (channel link + "Tekshirish") doesn't flicker away mid-loop (ADR-016).
    const [gate, setGate] = useState<TicketError | null>(null)
    const [cooling, setCooling] = useState(false) // post-429 verify cooldown (disables the button briefly)
    const lastReport = useRef(0)
    const videoRef = useRef<HTMLVideoElement>(null)
    const hlsRef = useRef<Hls | null>(null)
    const resumeAt = useRef(0) // seconds to seek to after a quality switch reloads the <video>
    const didInitialSeek = useRef(false) // guard: restore the stored position once per play session
    const hasQualities = Array.isArray(availableQualities) && availableQualities.length > 1
    const autoPlayTried = useRef(false)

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
    const onTime = (e: SyntheticEvent<HTMLVideoElement>) => {
        const v = e.currentTarget
        if (v.currentTime - lastReport.current >= 5) {
            lastReport.current = v.currentTime
            report(v)
        }
    }
    const onFlush = (e: SyntheticEvent<HTMLVideoElement>) => report(e.currentTarget)

    // Request a signed ticket, then play on success. The entitlement gate lives entirely
    // in the backend response (403 → required_action); we only branch on the outcome.
    const requestTicket = () => {
        // Client-side debounce: never fire a second request while one is in flight or during
        // the post-429 cooldown (avoid spamming the shared circuit breaker, ADR-016).
        if (!watchId || ticket.isPending || cooling) return
        hapticImpact('medium')
        ticket.mutate(
            { id: watchId, quality: quality === 'auto' ? undefined : quality },
            {
                onSuccess: () => {
                    // Fresh play session: let the next onLoadedMetadata restore the stored position (once).
                    didInitialSeek.current = false
                    resumeAt.current = 0
                    setResumedAt(null)
                    setMediaErrCode(null)
                    setGate(null)
                    setCooling(false)
                    setBlockedFootball(false)
                    setPlaying(true)
                    // Immersive Telegram fullscreen + guard against an accidental swipe-down close mid-playback.
                    requestFullscreen()
                    setClosingConfirmation(true)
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
        ticket.reset()
    }

    // Switch quality WITHOUT a new ticket: quality is an unsigned selector, so we rewrite the param on the
    // already-signed play URL and seek back to where the viewer was.
    const changeQuality = (q: Quality) => {
        if (q === quality) return
        resumeAt.current = videoRef.current?.currentTime ?? 0
        setResumedAt(null) // don't let the resume banner linger across a quality switch
        setMediaErrCode(null) // the new source may decode where the old one failed
        setBlockedFootball(false)
        setQuality(q)
        writeQuality(q)
    }
    const onLoadedMetadata = (e: SyntheticEvent<HTMLVideoElement>) => {
        const v = e.currentTarget
        setMediaErrCode(null) // metadata loaded → the current source is playable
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

    // <video> playback failed. Show an honest, gate-safe panel (no external handoff, Rule 5).
    const onVideoError = (e: SyntheticEvent<HTMLVideoElement>) => {
        hapticNotify('error')
        setMediaErrCode(e.currentTarget.error?.code ?? 0)
    }
    // Retry a transient failure: clear the panel and re-attach the signed source.
    const retryVideo = () => {
        setMediaErrCode(null)
        setBlockedFootball(false)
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

    const backdrop: React.CSSProperties = { background: tone ?? '#000' }

    // Not yet watchable (or no watch id) → coming-soon. Also the default until the backend
    // ships `is_watchable` / `watch_id`, so plain-browser behavior is unchanged.
    if (!isWatchable || !watchId) {
        return (
            <div className="wplayer">
                <div className="wplayer__frame" style={backdrop}>
                    {posterUrl && <img className="wplayer__poster" src={posterUrl} alt="" />}
                    <div className="wplayer__shade" aria-hidden="true" />
                    <div className="wplayer__soon">
                        <span className="wplayer__soon-badge">Tez orada</span>
                        <p className="wplayer__soon-note">Tomosha tez orada shu yerda ochiladi.</p>
                    </div>
                </div>
            </div>
        )
    }

    // Ticket resolved → native HTML5 video. The /v1/play endpoint serves HTTP Range, so
    // seeking works. autoPlay is allowed here because it follows a click / gated request.
    if (playing && ticket.data) {
        return (
            <div className="wplayer">
                {hasQualities && (
                    <div className="qtabs" role="group" aria-label="Sifat">
                        <button
                            type="button"
                            className={`qtab${quality === 'auto' ? ' is-active' : ''}`}
                            onClick={() => changeQuality('auto')}
                        >
                            Auto
                        </button>
                        {availableQualities!.map((q) => (
                            <button
                                key={q}
                                type="button"
                                className={`qtab${quality === q ? ' is-active' : ''}`}
                                onClick={() => changeQuality(q)}
                            >
                                {q}
                            </button>
                        ))}
                    </div>
                )}
                <div className="wplayer__frame">
                    <video
                        ref={videoRef}
                        className="wplayer__video"
                        controls
                        autoPlay
                        playsInline
                        onLoadedMetadata={onLoadedMetadata}
                        onTimeUpdate={onTime}
                        onPause={onFlush}
                        onEnded={onFlush}
                        onError={onVideoError}
                    >
                        Brauzeringiz videoni qo'llab-quvvatlamaydi.
                    </video>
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
                    {mediaErrCode != null && (() => {
                        const m = mediaErrorMessage(mediaErrCode, hasQualities)
                        return (
                            <div className="wplayer__fallback" role="alert">
                                <p className="wplayer__fallback-title">{m.title}</p>
                                <p className="wplayer__fallback-note">{m.note}</p>
                                {m.canRetry && (
                                    <button type="button" className="btn btn--ghost" onClick={retryVideo}>
                                        Qayta urinish
                                    </button>
                                )}
                            </div>
                        )
                    })()}
                </div>
                <div className="wplayer__foot">
                    <button className="btn btn--ghost" onClick={stopPlaying}>
                        Yopish
                    </button>
                </div>
            </div>
        )
    }

    return (
        <div className="wplayer">
            <div className="wplayer__frame" style={backdrop}>
                {posterUrl && <img className="wplayer__poster" src={posterUrl} alt="" />}
                <div className="wplayer__glow" aria-hidden="true" />
                <div className="wplayer__shade" aria-hidden="true" />
                <button
                    className="wplayer__play"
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
