/**
 * Viewer identity for server-side state (EP-2). The only trusted identity is the Telegram Mini-App initData
 * (HMAC-verified server-side). In a plain browser there is no initData → the app stays on its client-side
 * (localStorage) favorites/resume. So `hasIdentity()` gates whether favorites/resume also sync to the server.
 */
import { getTelegramInitData } from './telegram'

/** True when running inside the Telegram Mini-App with signed initData → server sync is available. */
export function hasIdentity(): boolean {
    return Boolean(getTelegramInitData())
}

/** Auth header for /api/me calls, or null when anonymous (plain browser). */
export function authHeaders(): Record<string, string> | null {
    const initData = getTelegramInitData()
    return initData ? { 'X-Telegram-Init-Data': initData } : null
}

/**
 * The Telegram user id parsed from initData — for NAMESPACING the local (localStorage) favorites/resume cache
 * only, never for trust. The server always re-verifies the HMAC; this is just so two accounts on one shared
 * device don't share (or cross-pollinate) each other's local lists (EP-2 review N1). Null when anonymous.
 */
export function viewerId(): string | null {
    const initData = getTelegramInitData()
    if (!initData) return null
    try {
        const user = new URLSearchParams(initData).get('user')
        if (!user) return null
        const id = (JSON.parse(user) as { id?: number | string }).id
        return id != null ? String(id) : null
    } catch {
        return null
    }
}

