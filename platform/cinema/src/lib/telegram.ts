/**
 * Telegram Mini App (WebApp) bridge.
 *
 * The public cinema SPA doubles as the Telegram Mini App. When it is opened inside
 * Telegram, `window.Telegram.WebApp` is injected by telegram-web-app.js (loaded from
 * index.html). Outside Telegram (a plain browser) that object is absent and every
 * helper below degrades to a no-op / null — the anonymous browser experience is
 * unaffected, so we never break plain-web playback of FREE_PUBLIC titles.
 */

/** Minimal shape of the members we actually use — not the full Telegram WebApp API. */
interface TelegramWebApp {
    initData?: string
    ready?: () => void
    expand?: () => void
}

declare global {
    interface Window {
        Telegram?: { WebApp?: TelegramWebApp }
    }
}

function webApp(): TelegramWebApp | null {
    return (typeof window !== 'undefined' && window.Telegram?.WebApp) || null
}

/** True when the SPA is running inside the Telegram Mini App container. */
export function isTelegramWebApp(): boolean {
    return Boolean(webApp()?.initData)
}

/**
 * Raw, HMAC-signed `initData` string. The backend verifies it (ADR-011) to derive a
 * TRUSTED telegram_id for the entitlement gate. Returns null in a plain browser, which
 * yields an anonymous ticket (FREE_PUBLIC still plays; gated titles return `login`).
 */
export function getTelegramInitData(): string | null {
    return webApp()?.initData || null
}

/** Signal readiness + request full height. Safe no-op outside Telegram. */
export function initTelegramWebApp(): void {
    const app = webApp()
    if (!app) return
    try {
        app.ready?.()
        app.expand?.()
    } catch {
        // Defensive: a Telegram SDK hiccup must never break app startup.
    }
}
