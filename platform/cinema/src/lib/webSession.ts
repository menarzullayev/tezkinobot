/**
 * Browser Login Widget session (ADR-025).
 *
 * Inside the Telegram Mini App the viewer is identified by signed `initData` and none of this runs.
 * In a plain browser there is no initData, so the viewer authenticates once with the Telegram Login
 * Widget and the server hands back an httpOnly session cookie.
 *
 * The cookie is deliberately unreadable from here — that is the point of httpOnly. So "am I logged
 * in?" is answered by asking the server (`/api/auth/me`) rather than by inspecting storage, and the
 * answer is cached in memory for the page's lifetime.
 */
import { api } from './api'

export interface WebUser {
    telegram_id: number
    username: string | null
    first_name: string | null
}

/** Raw payload the Telegram Login Widget hands to its callback. Passed through verbatim — the server
 *  re-derives the signature over exactly these fields, so reshaping it here would break the check. */
export interface TelegramWidgetPayload {
    id: number
    auth_date: number
    hash: string
    first_name?: string
    last_name?: string
    username?: string
    photo_url?: string
}

let cached: WebUser | null = null
let probed = false

/** Avoid infinite "Yuklanmoqda…" when /auth/me hangs (bad network / proxy). */
const ME_TIMEOUT_MS = 8000

/** The signed-in user, or null. Asks the server once per page load, then serves from memory. */
export async function currentWebUser(): Promise<WebUser | null> {
    if (probed) return cached
    try {
        const { data } = await api.get<WebUser>('/auth/me', {
            timeout: ME_TIMEOUT_MS,
        })
        cached = data
    } catch {
        // 401 / timeout / CORS — treat as signed-out so the login gate can render.
        cached = null
    }
    probed = true
    return cached
}

/** Synchronous view of the last probe — for render paths that cannot await. */
export function knownWebUser(): WebUser | null {
    return cached
}

/** Exchange a widget payload for the session cookie. Throws when Telegram's signature is refused. */
export async function loginWithWidget(payload: TelegramWidgetPayload): Promise<WebUser> {
    const { data } = await api.post<WebUser>('/auth/telegram-widget', payload)
    cached = data
    probed = true
    return data
}

export async function logoutWeb(): Promise<void> {
    try {
        await api.post('/auth/web-logout')
    } finally {
        cached = null
        probed = true
        try {
            const { clearProfilesCache } = await import('./profiles')
            clearProfilesCache()
        } catch {
            /* ignore */
        }
    }
}

/** Mark a freshly logged-in user as known (e.g. after widget success) without re-probing. */
export function rememberWebUser(user: WebUser): void {
    cached = user
    probed = true
}
