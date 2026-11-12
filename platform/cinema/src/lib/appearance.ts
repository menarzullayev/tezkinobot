/**
 * Viewer-selectable appearance: a LAYOUT (structure) and a SKIN (look). See
 * docs/design/2026-11-13-appearance-system.md. Light / dark stays in `lib/theme.ts`.
 *
 * The choice lives in localStorage (`tezkino.appearance`) and is reflected as `data-layout` / `data-skin`
 * on <html>. A signed-in viewer (Telegram Mini-App initData) also syncs it to `/api/me/appearance`, so the
 * look follows them across devices. Everything here is best-effort: a failure leaves the local choice alone.
 */
import { useSyncExternalStore } from 'react'
import { authHeaders } from './identity'

export const LAYOUT_IDS = ['classic', 'afisha', 'kod', 'arxiv'] as const
export type LayoutId = (typeof LAYOUT_IDS)[number]

export const SKIN_IDS = [
    'native',
    'dashboard',
    'swiss',
    'flat',
    'material',
    'editorial',
    'neobrutalism',
    'terminal',
    'glass',
    'neumorphism',
    'clay',
    'aurora',
    'skeuomorphism',
] as const
export type SkinId = (typeof SKIN_IDS)[number]

export interface Appearance {
    layout: LayoutId
    skin: SkinId
}

export const DEFAULT_APPEARANCE: Appearance = { layout: 'classic', skin: 'native' }

export const APPEARANCE_KEY = 'tezkino.appearance'
export const APPEARANCE_API = '/api/me/appearance'

export function isLayoutId(v: unknown): v is LayoutId {
    return typeof v === 'string' && (LAYOUT_IDS as readonly string[]).includes(v)
}

export function isSkinId(v: unknown): v is SkinId {
    return typeof v === 'string' && (SKIN_IDS as readonly string[]).includes(v)
}

/** Validate untrusted input (localStorage, server). Any bad field falls back to its default, independently. */
export function parseAppearance(raw: unknown): Appearance {
    let obj: unknown = raw
    if (typeof raw === 'string') {
        try {
            obj = JSON.parse(raw)
        } catch {
            return { ...DEFAULT_APPEARANCE }
        }
    }
    const o = (obj && typeof obj === 'object' ? obj : {}) as Record<string, unknown>
    return {
        layout: isLayoutId(o.layout) ? o.layout : DEFAULT_APPEARANCE.layout,
        skin: isSkinId(o.skin) ? o.skin : DEFAULT_APPEARANCE.skin,
    }
}

function readLocal(): Appearance {
    try {
        return parseAppearance(localStorage.getItem(APPEARANCE_KEY))
    } catch {
        return { ...DEFAULT_APPEARANCE }
    }
}

let current: Appearance = readLocal()
const listeners = new Set<() => void>()

/** Reflect the choice on the document root. Safe to call before React mounts. */
export function applyAppearance(a: Appearance = current): void {
    if (typeof document === 'undefined') return
    const root = document.documentElement
    root.dataset.layout = a.layout
    root.dataset.skin = a.skin
}

function emit(): void {
    for (const fn of listeners) fn()
}

function persistLocal(a: Appearance): void {
    try {
        localStorage.setItem(APPEARANCE_KEY, JSON.stringify(a))
    } catch {
        /* ignore (private mode, quota) */
    }
}

async function pushServer(a: Appearance): Promise<void> {
    const h = authHeaders()
    if (!h) return
    try {
        await fetch(APPEARANCE_API, {
            method: 'PUT',
            headers: { ...h, 'Content-Type': 'application/json' },
            body: JSON.stringify(a),
        })
    } catch {
        /* best-effort */
    }
}

/** Set (part of) the appearance: updates the DOM, the local copy, and — when signed in — the server. */
export function setAppearance(patch: Partial<Appearance>): void {
    const next = parseAppearance({ ...current, ...patch })
    if (next.layout === current.layout && next.skin === current.skin) return
    current = next
    persistLocal(next)
    applyAppearance(next)
    emit()
    void pushServer(next)
}

/**
 * Once per app start, for a signed-in viewer: adopt the server's choice (it is the cross-device source of
 * truth). When the server has nothing stored it returns the defaults — then a non-default local choice is
 * pushed up instead of being overwritten.
 */
export async function pullAppearance(): Promise<void> {
    const h = authHeaders()
    if (!h) return
    try {
        const res = await fetch(APPEARANCE_API, { headers: h })
        if (!res.ok) return
        const body = (await res.json()) as { layout?: unknown; skin?: unknown; stored?: unknown }
        const server = parseAppearance(body)
        const serverHasChoice = body.stored === true
        if (serverHasChoice) {
            if (server.layout !== current.layout || server.skin !== current.skin) {
                current = server
                persistLocal(server)
                applyAppearance(server)
                emit()
            }
        } else if (current.layout !== DEFAULT_APPEARANCE.layout || current.skin !== DEFAULT_APPEARANCE.skin) {
            void pushServer(current)
        }
    } catch {
        /* best-effort */
    }
}

export function getAppearance(): Appearance {
    return current
}

export function useAppearance(): Appearance {
    return useSyncExternalStore(
        (fn) => {
            listeners.add(fn)
            return () => listeners.delete(fn)
        },
        () => current,
        () => DEFAULT_APPEARANCE,
    )
}

/** Test seam: re-read storage and drop listeners. */
export function __resetAppearanceForTests(): void {
    current = readLocal()
    listeners.clear()
}

// ---------------------------------------------------------------------------
// Picker open/close — a tiny event bus so every layout's top-bar button can open the one shared picker.
// ---------------------------------------------------------------------------

export const OPEN_PICKER_EVENT = 'tezkino:open-appearance'

export function openAppearancePicker(): void {
    if (typeof window !== 'undefined') window.dispatchEvent(new Event(OPEN_PICKER_EVENT))
}
