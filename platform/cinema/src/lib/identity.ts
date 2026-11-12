/**
 * Viewer identity for server-side state (EP-2 + ADR-025).
 *
 * Trusted sources: Telegram Mini-App initData, or browser Login Widget session (httpOnly cookie).
 * Anonymous browsers stay on client-side favorites/resume only.
 */
import { getTelegramInitData } from './telegram'
import { knownWebUser } from './webSession'

/** True when Mini-App initData is present OR a web session user is known. */
export function hasIdentity(): boolean {
    return Boolean(getTelegramInitData()) || Boolean(knownWebUser())
}

/**
 * Auth headers for /api/me calls.
 * - Mini App: X-Telegram-Init-Data
 * - Web session: empty object (cookie sent via credentials: 'include')
 * - Anonymous: null
 */
export function authHeaders(): Record<string, string> | null {
    const initData = getTelegramInitData()
    if (initData) return { 'X-Telegram-Init-Data': initData }
    if (knownWebUser()) return {}
    return null
}

/**
 * Telegram user id for NAMESPACING localStorage only — never for trust.
 * Prefers initData parse; falls back to known web session user.
 */
export function viewerId(): string | null {
    const initData = getTelegramInitData()
    if (initData) {
        try {
            const user = new URLSearchParams(initData).get('user')
            if (!user) return null
            const id = (JSON.parse(user) as { id?: number | string }).id
            return id != null ? String(id) : null
        } catch {
            return null
        }
    }
    const web = knownWebUser()
    return web ? String(web.telegram_id) : null
}
