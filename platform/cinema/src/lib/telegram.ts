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
    version?: string
    colorScheme?: 'light' | 'dark'
    isVersionAtLeast?: (version: string) => boolean
    ready?: () => void
    expand?: () => void
    setHeaderColor?: (color: string) => void
    setBackgroundColor?: (color: string) => void
    enableClosingConfirmation?: () => void
    disableClosingConfirmation?: () => void
    requestFullscreen?: () => void
    exitFullscreen?: () => void
    openTelegramLink?: (url: string) => void
    openLink?: (url: string, options?: { try_instant_view?: boolean }) => void
    onEvent?: (event: string, cb: () => void) => void
    HapticFeedback?: {
        impactOccurred?: (style: 'light' | 'medium' | 'heavy' | 'rigid' | 'soft') => void
        selectionChanged?: () => void
        notificationOccurred?: (type: 'error' | 'success' | 'warning') => void
    }
    BackButton?: {
        show?: () => void
        hide?: () => void
        onClick?: (cb: () => void) => void
        offClick?: (cb: () => void) => void
    }
}

declare global {
    interface Window {
        Telegram?: { WebApp?: TelegramWebApp }
    }
}

function webApp(): TelegramWebApp | null {
    return (typeof window !== 'undefined' && window.Telegram?.WebApp) || null
}

/**
 * Minimum Mini App API version for each feature we call.
 *
 * Optional chaining is NOT enough here. telegram-web-app.js defines every method regardless of the
 * client's version and warns internally when the version is too low
 * ("[Telegram.WebApp] Header color is not supported in version 6.0"), so `app.setHeaderColor?.()`
 * still fires the call and still logs. The version has to be checked BEFORE calling.
 */
const MIN_VERSION = {
    headerColor: '6.1',
    backgroundColor: '6.1',
    haptic: '6.1',
    backButton: '6.1',
    closingConfirmation: '6.2',
    fullscreen: '8.0',
} as const

/** Compare dotted version strings ("6.0" < "6.1" < "6.10" < "7.2"), padding missing parts with 0. */
export function versionAtLeast(current: string | undefined, min: string): boolean {
    if (!current) return false
    const a = current.split('.').map((p) => Number.parseInt(p, 10))
    const b = min.split('.').map((p) => Number.parseInt(p, 10))
    for (let i = 0; i < Math.max(a.length, b.length); i++) {
        const x = Number.isFinite(a[i]) ? a[i] : 0
        const y = Number.isFinite(b[i]) ? b[i] : 0
        if (x !== y) return x > y
    }
    return true
}

/** True when the running Telegram client supports `min`. Prefers the SDK's own check. */
function supports(min: string): boolean {
    const app = webApp()
    if (!app) return false
    try {
        if (typeof app.isVersionAtLeast === 'function') return app.isVersionAtLeast(min)
    } catch {
        /* fall through to the local comparison */
    }
    return versionAtLeast(app.version, min)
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

/**
 * Best-effort Telegram user id, parsed from the `user` param inside `initData`.
 * Used only as an optional `reporter_ref` on complaints — never for trust decisions
 * (that stays server-side via the signed init-data). Returns null in a plain browser
 * or when the field is absent/malformed, so the report simply stays anonymous.
 */
export function getTelegramUserId(): number | null {
    const initData = getTelegramInitData()
    if (!initData) return null
    try {
        const userRaw = new URLSearchParams(initData).get('user')
        if (!userRaw) return null
        const user = JSON.parse(userRaw) as { id?: unknown }
        return typeof user.id === 'number' && Number.isFinite(user.id) ? user.id : null
    } catch {
        return null
    }
}

/** Signal readiness, expand to full height, and blend the Telegram chrome with our palette.
 *  Safe no-op outside Telegram. */
export function initTelegramWebApp(): void {
    const app = webApp()
    if (!app) return
    try {
        app.ready?.()
        app.expand?.()
        syncTelegramChrome()
        // Re-blend the header/background whenever Telegram's theme flips (Day/Night).
        app.onEvent?.('themeChanged', syncTelegramChrome)
    } catch {
        // Defensive: a Telegram SDK hiccup must never break app startup.
    }
}

/** Match Telegram's header + background to OUR page background so the Mini-App chrome doesn't jar against the
 *  branded surface. Reads the resolved `--h-bg` / `--h-panel` design tokens. No-op outside Telegram. */
export function syncTelegramChrome(): void {
    const app = webApp()
    if (!app || typeof document === 'undefined') return
    try {
        const css = getComputedStyle(document.documentElement)
        const bg = css.getPropertyValue('--h-bg').trim()
        const panel = css.getPropertyValue('--h-panel').trim() || bg
        // Pre-6.1 clients keep Telegram's own chrome. Slightly off-brand beats a warning per launch.
        if (bg && supports(MIN_VERSION.backgroundColor)) app.setBackgroundColor?.(bg)
        if (panel && supports(MIN_VERSION.headerColor)) app.setHeaderColor?.(panel)
    } catch {
        /* best-effort */
    }
}

/** Light haptic feedback for a positive tap (play, favorite). No-op outside Telegram. */
export function hapticImpact(style: 'light' | 'medium' | 'heavy' | 'rigid' | 'soft' = 'light'): void {
    if (!supports(MIN_VERSION.haptic)) return
    try {
        webApp()?.HapticFeedback?.impactOccurred?.(style)
    } catch {
        /* best-effort */
    }
}

/** Haptic for a success/error outcome (unlock, playback error). No-op outside Telegram. */
export function hapticNotify(type: 'error' | 'success' | 'warning'): void {
    if (!supports(MIN_VERSION.haptic)) return
    try {
        webApp()?.HapticFeedback?.notificationOccurred?.(type)
    } catch {
        /* best-effort */
    }
}

/** Enter/exit Telegram fullscreen (Mini App 2.0) for an immersive player. No-op outside Telegram / older clients. */
export function requestFullscreen(): void {
    if (!supports(MIN_VERSION.fullscreen)) return
    try {
        webApp()?.requestFullscreen?.()
    } catch {
        /* best-effort */
    }
}
export function exitFullscreen(): void {
    if (!supports(MIN_VERSION.fullscreen)) return
    try {
        webApp()?.exitFullscreen?.()
    } catch {
        /* best-effort */
    }
}

/**
 * Open an external link from the Mini App (ADR-016 channel gate). A Telegram deep-link
 * (t.me/… or tg://…) goes through the native `openTelegramLink` so the channel opens
 * INSIDE Telegram — a plain `<a target="_blank">` is unreliable in the Mini-App webview.
 * Other links use `openLink`. Outside Telegram (plain browser) we fall back to window.open.
 * No-op for an empty url.
 */
export function openTelegramLink(url: string): void {
    if (!url) return
    const app = webApp()
    try {
        const isTelegramLink = /^https?:\/\/t\.me\//i.test(url) || /^tg:\/\//i.test(url)
        if (app?.openTelegramLink && isTelegramLink) {
            app.openTelegramLink(url)
            return
        }
        if (app?.openLink) {
            app.openLink(url)
            return
        }
    } catch {
        /* fall through to window.open */
    }
    if (typeof window !== 'undefined') window.open(url, '_blank', 'noopener,noreferrer')
}

/** Guard against an accidental swipe-down closing the app mid-playback / mid-checkout. No-op outside Telegram. */
export function setClosingConfirmation(on: boolean): void {
    const app = webApp()
    if (!app || !supports(MIN_VERSION.closingConfirmation)) return
    try {
        if (on) app.enableClosingConfirmation?.()
        else app.disableClosingConfirmation?.()
    } catch {
        /* best-effort */
    }
}

/**
 * Wire Telegram's native BackButton to an in-app handler for the duration of a screen. Returns a cleanup that
 * hides the button and detaches the handler. No-op (returns a no-op cleanup) outside Telegram.
 */
export function showBackButton(onBack: () => void): () => void {
    const app = webApp()
    const bb = app?.BackButton
    // Pre-6.1 has no native back button; the in-app "Orqaga" control stays the way back, so nothing is lost.
    if (!bb || !supports(MIN_VERSION.backButton)) return () => {}
    try {
        bb.onClick?.(onBack)
        bb.show?.()
    } catch {
        /* best-effort */
    }
    return () => {
        try {
            bb.offClick?.(onBack)
            bb.hide?.()
        } catch {
            /* best-effort */
        }
    }
}
