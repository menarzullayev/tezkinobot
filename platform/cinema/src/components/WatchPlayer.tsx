import { useState } from 'react'
import { useCreateTicket } from '../lib/api'
import type { TicketError } from '../lib/api'

interface WatchPlayerProps {
    /** Opaque id passed to POST /v1/ticket. Null until the backend flags the title. */
    watchId: string | null
    /** Backend watch-boundary flag; only an enabled play button when true. */
    isWatchable: boolean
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
 * Watch button + inline player for the title detail page.
 *
 * When the title is watchable, tapping "Tomosha qilish" requests a signed ticket
 * (POST /v1/ticket) and, on success, plays the HMAC Range stream in a native
 * <video>. A 403 renders the entitlement gate; other failures render an error.
 * When the title is not watchable it stays a clear "Tez orada" disabled state.
 */
export default function WatchPlayer({ watchId, isWatchable }: WatchPlayerProps) {
    const ticket = useCreateTicket()
    const [playing, setPlaying] = useState(false)

    // Not yet watchable (or no watch id) → coming-soon. Also the default until the
    // backend ships `is_watchable` / `watch_id`, so plain-browser behavior is unchanged.
    if (!isWatchable || !watchId) {
        return (
            <div className="detail__actions">
                <button className="btn btn--primary" disabled title="Tez orada">
                    ▶ Tomosha qilish
                </button>
                <span className="detail__hint">Tomosha tez orada shu yerda.</span>
            </div>
        )
    }

    const requestTicket = () => {
        ticket.mutate({ id: watchId }, { onSuccess: () => setPlaying(true) })
    }

    // Ticket resolved → native HTML5 video. The /v1/play endpoint serves HTTP Range,
    // so seeking works. autoPlay is allowed here because it follows a click.
    if (playing && ticket.data) {
        return (
            <div className="player-region">
                <div className="player">
                    <video src={ticket.data.playUrl} controls autoPlay playsInline>
                        Brauzeringiz videoni qo'llab-quvvatlamaydi.
                    </video>
                </div>
                <div className="detail__actions">
                    <button
                        className="btn btn--ghost"
                        onClick={() => {
                            setPlaying(false)
                            ticket.reset()
                        }}
                    >
                        Yopish
                    </button>
                </div>
            </div>
        )
    }

    return (
        <>
            <div className="detail__actions">
                <button className="btn btn--primary" onClick={requestTicket} disabled={ticket.isPending}>
                    {ticket.isPending ? 'Yuklanmoqda…' : '▶ Tomosha qilish'}
                </button>
                {!ticket.isError && <span className="detail__hint">Tomosha shu yerda ochiladi.</span>}
            </div>
            {ticket.isError && ticket.error && <WatchGate error={ticket.error} onRetry={requestTicket} />}
        </>
    )
}
