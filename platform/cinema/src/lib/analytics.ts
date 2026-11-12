/**
 * External product analytics (ADR-021, the client half).
 *
 * INERT BY DEFAULT. With no `VITE_ANALYTICS_KEY` at build time this module sends nothing, registers no
 * globals and opens no connections — the same "credential-free core" posture payments uses: the code can land
 * and be reviewed before the account exists, and turning it on is a rebuild, not a code change.
 *
 * PRIVACY BOUNDARY (ADR-021, non-negotiable): the raw `telegram_id` and the raw `initData` NEVER leave the
 * device. The only identifier sent is a SHA-256 hash, which is stable enough to count returning users and
 * useless for identifying one. The server-side `AnalyticsEvent` log keeps the real id — that is our own store,
 * and it is the source of truth when the two layers disagree.
 *
 * PROVIDER SEAM: the concrete provider (PostHog / Umami / …) is still a PO choice, so the transport here is a
 * deliberately dumb JSON POST to `VITE_ANALYTICS_HOST`. The expensive part of instrumentation — deciding
 * WHICH events matter and calling them at the right places — is provider-independent and is what this file
 * makes permanent. Swapping in a provider SDK later touches only `send()`.
 */

const KEY = import.meta.env.VITE_ANALYTICS_KEY ?? ''
const HOST = (import.meta.env.VITE_ANALYTICS_HOST ?? '').replace(/\/$/, '')

/** True when the external layer is configured. Everything below no-ops when false. */
export const analyticsEnabled = Boolean(KEY && HOST)

let hashedId: string | null = null

/** SHA-256 → hex. Returns null when SubtleCrypto is unavailable (insecure context) — then we stay anonymous. */
async function sha256Hex(input: string): Promise<string | null> {
    try {
        const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(input))
        return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('')
    } catch {
        return null
    }
}

/**
 * Bind a stable pseudonymous id for subsequent events.
 *
 * Salted with the ingest key so the same telegram_id produces a DIFFERENT hash for a different project —
 * without the salt, a raw id hash is trivially reversible by anyone who can enumerate telegram ids.
 */
export async function identify(telegramId: number | null | undefined): Promise<void> {
    if (!analyticsEnabled || !telegramId) return
    hashedId = await sha256Hex(`${KEY}:${telegramId}`)
}

function send(payload: Record<string, unknown>): void {
    const body = JSON.stringify(payload)
    try {
        // keepalive so an event fired during navigation (e.g. "play clicked" → player route) still leaves.
        void fetch(`${HOST}/e`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body,
            keepalive: true,
            mode: 'cors',
        }).catch(() => {
            /* measurement must never surface to the user */
        })
    } catch {
        /* ditto — a tracker failure is not a product failure (ADR-021) */
    }
}

/**
 * Record one product event. Silent no-op when unconfigured.
 *
 * Never pass raw ids, titles a user typed, or anything from `initData` in `props` — see the privacy boundary
 * above. Content is referenced by its public `tezkino_id`, which is already public in the URL.
 */
export function track(name: string, props: Record<string, unknown> = {}): void {
    if (!analyticsEnabled) return
    send({
        k: KEY,
        n: name,
        id: hashedId, // null until identify() runs, or when SubtleCrypto is unavailable
        p: props,
        t: Date.now(),
        // Distinguishes the Mini App from a plain browser — the single most important segmentation now that
        // the whole catalog is CHANNEL_GATED and browsers can never play (§18.15).
        s: typeof window !== 'undefined' && (window as { Telegram?: unknown }).Telegram ? 'miniapp' : 'web',
    })
}

/** Event names — kept in one place so they cannot drift from the server-side names in `app/analytics.py`. */
export const EV = {
    catalogViewed: 'catalog.viewed',
    searchPerformed: 'search.performed',
    titleViewed: 'title.viewed',
    playClicked: 'play.clicked',
    gateShown: 'gate.shown',
    gateCtaClicked: 'gate.cta_clicked',
    /** §18.5 (b): ungated preview peek started / ended before the entitlement gate. */
    previewStarted: 'preview.started',
    previewEnded: 'preview.ended',
} as const
