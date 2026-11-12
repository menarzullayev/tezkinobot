/**
 * Telegram Login Widget is bound to a single BotFather `/setdomain` host (ADR-025 §6):
 * `tezkino.bugvector.uz`. Preview / pages.dev origins cannot run the widget.
 */

export const CANONICAL_WEB_ORIGIN =
    (import.meta.env.VITE_PUBLIC_ORIGIN as string | undefined)?.replace(/\/$/, '') ||
    'https://tezkino.bugvector.uz'

/** True when this page may mount the Telegram Login Widget. */
export function isLoginWidgetHost(hostname: string = window.location.hostname): boolean {
    try {
        return hostname === new URL(CANONICAL_WEB_ORIGIN).hostname
    } catch {
        return hostname === 'tezkino.bugvector.uz'
    }
}

/** Production profile URL (keeps path + query so ?tab=… survives). */
export function canonicalProfileUrl(pathWithSearch: string = '/profile'): string {
    const path = pathWithSearch.startsWith('/') ? pathWithSearch : `/${pathWithSearch}`
    return `${CANONICAL_WEB_ORIGIN}${path}`
}
