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
    /** Bot `@username` for the Login Widget on a LOGIN gate; null when there is no sign-in path. */
    loginBotUsername: string | null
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
                // ADR-025: the browser is no longer a dead end — signing in with Telegram plays the film
                // right here, so the copy must stop telling the viewer it is impossible.
                return {
                    title: 'Tomosha uchun Telegram bilan kiring',
                    note: 'Quyidagi tugma orqali kiring — film shu sahifada ochiladi.',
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
/**
 * `@username` from a bot deep-link, for the Login Widget (ADR-025).
 *
 * Accepts `https://t.me/<name>`, with or without a `?start=` tail. Returns null for anything that is
 * not a plain t.me bot link — a group invite (`t.me/+hash`, `t.me/joinchat/...`) has no username to
 * mount a widget on, and guessing one would render a button that can never authenticate.
 */
export function botUsernameFrom(botUrl: string | null | undefined): string | null {
    if (!botUrl) return null
    try {
        const parsed = new URL(botUrl)
        if (!/(^|\.)t\.me$/i.test(parsed.hostname)) return null
        // Exactly ONE path segment. `t.me/joinchat/<hash>` also starts with a word that looks like a
        // username, so matching only the first segment would mount the widget on a bot that does not
        // exist. `t.me/+<hash>` is already excluded by the character class.
        const segments = parsed.pathname.split('/').filter(Boolean)
        if (segments.length !== 1) return null
        const name = segments[0]
        return /^[A-Za-z0-9_]{4,32}$/.test(name) ? name : null
    } catch {
        return null
    }
}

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
    // ADR-025: the browser is no longer a dead end — the Login Widget can acquire an identity here, so
    // retrying a LOGIN gate can now succeed. The widget needs the bot's @username, and the deny already
    // carries the bot deep-link (https://t.me/<username>), so derive it rather than adding a round trip.
    const loginBotUsername = isLogin ? botUsernameFrom(bot) : null
    const canRetry =
        error.status !== 404 &&
        error.requiredAction !== 'premium_required' &&
        error.requiredAction !== 'purchase_required' &&
        // A LOGIN gate is retryable only once a sign-in path exists. Without a resolvable bot username the
        // widget cannot render, so the old dead-end behaviour still applies and retry stays hidden.
        (!isLogin || Boolean(loginBotUsername))
    return {
        canRetry,
        isJoin,
        joinUrl,
        joinChannels,
        openUrl,
        loginBotUsername,
        verifyLabel: isJoin ? '✅ Tekshirish' : 'Qayta urinish',
        verifyBusyLabel: isJoin ? 'Tekshirilmoqda…' : 'Qayta urinilmoqda…',
    }
}
