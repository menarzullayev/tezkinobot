import { forwardRef, useImperativeHandle, useRef, useState, type SyntheticEvent } from 'react'
import { useCreateTicket } from '../lib/api'
import type { TicketError } from '../lib/api'
import { readQuality, withQuality, writeQuality, type Quality } from '../lib/quality'
import { exitFullscreen, hapticImpact, hapticNotify, requestFullscreen, setClosingConfirmation } from '../lib/telegram'

interface WatchPlayerProps {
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
}

/** Imperative handle so the hero CTA / episode rows can start the SAME gated request. */
export interface WatchPlayerHandle {
    play: () => void
}

/** Uzbek, sentence-case copy for a gate / error outcome. */
function gateMessage(error: TicketError): { title: string; note?: string } {
    if (error.status === 404) {
        return { title: 'Kontent topilmadi', note: 'Bu film hozircha tomosha uchun tayyor emas.' }
    }
    if (error.status === 403) {
        switch (error.requiredAction) {
            case 'join_channel':
                return {
                    title: "Tomosha uchun kanalga a'zo bo'ling",
                    note: "Telegram kanalimizga qo'shiling, so'ng qayta urinib ko'ring.",
                }
            case 'login':
                return {
                    title: 'Tomosha uchun ilovaga kiring',
                    note: 'Mini ilovani Telegram orqali oching.',
                }
            case 'premium_required':
                return { title: 'Bu film Premium uchun', note: 'Premium obuna tez orada.' }
            case 'purchase_required':
                return { title: 'Bu filmni sotib olish kerak', note: "To'lov imkoniyati tez orada." }
            default:
                return { title: "Tomosha uchun ruxsat yo'q", note: "Keyinroq qayta urinib ko'ring." }
        }
    }
    return { title: 'Xatolik yuz berdi', note: "Birozdan so'ng qayta urinib ko'ring." }
}

/** Gate / error panel shown when a ticket request fails. */
function WatchGate({ error, onRetry }: { error: TicketError; onRetry: () => void }) {
    const { title, note } = gateMessage(error)
    // Retry helps after joining a channel / signing in, or on a transient error — but not
    // when the title is missing (404) or behind a not-yet-shipped paywall.
    const canRetry =
        error.status !== 404 &&
        error.requiredAction !== 'premium_required' &&
        error.requiredAction !== 'purchase_required'

    return (
        <div className="watch-gate" role="alert">
            <p className="watch-gate__title">{title}</p>
            {note && <p className="watch-gate__note">{note}</p>}
            {canRetry && (
                <button className="btn btn--ghost" onClick={onRetry}>
                    Qayta urinish
                </button>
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
    { watchId, isWatchable, tone, posterUrl, onProgress, availableQualities },
    ref,
) {
    const ticket = useCreateTicket()
    const [playing, setPlaying] = useState(false)
    const [quality, setQuality] = useState<Quality>(readQuality)
    const lastReport = useRef(0)
    const videoRef = useRef<HTMLVideoElement>(null)
    const resumeAt = useRef(0) // seconds to seek to after a quality switch reloads the <video>
    const hasQualities = Array.isArray(availableQualities) && availableQualities.length > 1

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
        if (!watchId) return
        hapticImpact('medium')
        ticket.mutate(
            { id: watchId, quality: quality === 'auto' ? undefined : quality },
            {
                onSuccess: () => {
                    setPlaying(true)
                    // Immersive Telegram fullscreen + guard against an accidental swipe-down close mid-playback.
                    requestFullscreen()
                    setClosingConfirmation(true)
                },
                onError: () => hapticNotify('error'),
            },
        )
    }

    // Leave the player: undo the Telegram fullscreen + closing guard.
    const stopPlaying = () => {
        exitFullscreen()
        setClosingConfirmation(false)
        setPlaying(false)
        ticket.reset()
    }

    // Switch quality WITHOUT a new ticket: quality is an unsigned selector, so we rewrite the param on the
    // already-signed play URL and seek back to where the viewer was.
    const changeQuality = (q: Quality) => {
        if (q === quality) return
        resumeAt.current = videoRef.current?.currentTime ?? 0
        setQuality(q)
        writeQuality(q)
    }
    const onLoadedMetadata = (e: SyntheticEvent<HTMLVideoElement>) => {
        if (resumeAt.current > 0) {
            e.currentTarget.currentTime = resumeAt.current
            resumeAt.current = 0
        }
    }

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
                        src={withQuality(ticket.data.playUrl, quality)}
                        controls
                        autoPlay
                        playsInline
                        onLoadedMetadata={onLoadedMetadata}
                        onTimeUpdate={onTime}
                        onPause={onFlush}
                        onEnded={onFlush}
                    >
                        Brauzeringiz videoni qo'llab-quvvatlamaydi.
                    </video>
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
            {ticket.isError && ticket.error && <WatchGate error={ticket.error} onRetry={requestTicket} />}
        </div>
    )
})

export default WatchPlayer
