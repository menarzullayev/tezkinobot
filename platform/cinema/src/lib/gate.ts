/**
 * Pure, presentation-only mapping from a ticket failure to the watch-gate UI.
 *
 * The entitlement decision is 100% server-side (a 403 `required_action`, ADR-011); this
 * module never trusts client state — it only turns the backend's outcome into Uzbek copy
 * and the right set of buttons. Kept framework-free so it's unit-testable without a DOM.
 *
 * ADR-016 (CHANNEL_GATED join/verify): a `join_channel` gate becomes a finished funnel
 * step — a "📢 Kanalga qo'shil" link (from the 403's `channel_url`) plus a "✅ Tekshirish"
 * button that simply re-requests the ticket (the gate re-checks membership live, no cache).
 */
import type { TicketError } from './api'

/** Uzbek, sentence-case copy for a gate / error outcome. */
export interface GateCopy {
    title: string
    note?: string
}

/** Which affordances the gate panel should render for a given failure. */
export interface GateActions {
    /** Render the verify / retry button. False for terminal states (404, not-yet-shipped paywalls). */
    canRetry: boolean
    /** Every channel to join (sold slots). Empty when the gate is the single own channel. */
    joinChannels: { title: string; url: string }[]
    /** True for a live-verifiable channel-membership gate (join → verify loop). */
    isJoin: boolean
    /** JOIN_CHANNEL deep-link when the backend supplied one; null hides the join button (dev/absent). */
    joinUrl: string | null
    /**
     * LOGIN deep-link to the bot, for the browser dead end: `initData` exists only inside the Mini App, so a
     * viewer-bound title can NEVER play in a plain browser and "Tekshirish" would loop forever. Null when the
     * backend supplied no link (dev/absent) — then the panel falls back to copy alone.
     */
    openUrl: string | null
    /** Idle label for the verify / retry button. */
    verifyLabel: string
    /** In-flight label for the verify / retry button (debounce feedback). */
    verifyBusyLabel: string
}

/** Copy for the gate title + note, branching on HTTP status and `required_action`. */
export function gateMessage(error: TicketError): GateCopy {
    if (error.status === 404) {
        return { title: 'Kontent topilmadi', note: 'Bu film hozircha tomosha uchun tayyor emas.' }
    }
    if (error.status === 429) {
        // Verify-spam rate-limit (ADR-016): ask the viewer to wait out the short cooldown.
        return { title: 'Biroz kuting', note: "Bir zumdan so'ng qayta tekshiring." }
    }
    if (error.status === 403) {
        switch (error.requiredAction) {
            case 'join_channel':
                return {
                    title: "Tomosha uchun kanalga a'zo bo'ling",
                    note: "Telegram kanalimizga qo'shiling, so'ng «Tekshirish» tugmasini bosing.",
                }
            case 'login':
                return {
                    title: 'Tomosha uchun Telegram’da oching',
                    note: 'Bu film Telegram ilovasi ichida ochiladi — brauzerda tomosha qilib bo‘lmaydi.',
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

/**
 * Decide which buttons the gate shows. Retry helps after joining a channel / signing in, or
 * on a transient error — but not when the title is missing (404) or behind a not-yet-shipped
 * paywall. A `join_channel` gate additionally exposes the channel link (when present) and
 * relabels retry → "Tekshirish" (the verify action = re-check membership).
 */
export function gateActions(error: TicketError): GateActions {
    const isJoin = error.status === 403 && error.requiredAction === 'join_channel'
    const url = error.channelUrl?.trim()
    const joinUrl = isJoin && url ? url : null
    // ADR-023 #5/#10: with sold slots the viewer must join several. `joinUrl` stays the blocking one so a
    // single-button render still converges; `joinChannels` lets the UI clear them all in one pass.
    const joinChannels = isJoin ? error.channels.filter((c) => c.url?.trim()) : []
    const isLogin = error.status === 403 && error.requiredAction === 'login'
    const bot = error.botUrl?.trim()
    const openUrl = isLogin && bot ? bot : null
    const canRetry =
        error.status !== 404 &&
        error.requiredAction !== 'premium_required' &&
        error.requiredAction !== 'purchase_required' &&
        // Retrying a LOGIN gate in a browser can never succeed — there is no initData to acquire here.
        // Offer the way out (openUrl) instead of a button that is guaranteed to fail.
        !isLogin
    return {
        canRetry,
        isJoin,
        joinUrl,
        joinChannels,
        openUrl,
        verifyLabel: isJoin ? '✅ Tekshirish' : 'Qayta urinish',
        verifyBusyLabel: isJoin ? 'Tekshirilmoqda…' : 'Qayta urinilmoqda…',
    }
}
