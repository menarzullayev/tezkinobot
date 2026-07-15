/**
 * Light / dark theme for the cinema shell. The handoff ships a toggle: the light
 * ("Kunduzgi") surfaces are the parchment palette; the dark ("Tungi") surfaces reuse
 * the watch-screen ink tones. We persist the choice and reflect it as `data-theme`
 * on <html> so the CSS custom properties switch.
 */
import { useSyncExternalStore } from 'react'

export type Theme = 'light' | 'dark'

const KEY = 'tezkino.theme'

function read(): Theme {
    try {
        const saved = localStorage.getItem(KEY)
        if (saved === 'light' || saved === 'dark') return saved
    } catch {
        /* ignore */
    }
    return 'light'
}

let current: Theme = read()
const listeners = new Set<() => void>()

/** Reflect the active theme on the document root. Safe to call before React mounts. */
export function applyTheme(theme: Theme = current): void {
    if (typeof document !== 'undefined') {
        document.documentElement.dataset.theme = theme
    }
}

function set(theme: Theme) {
    current = theme
    try {
        localStorage.setItem(KEY, theme)
    } catch {
        /* ignore */
    }
    applyTheme(theme)
    for (const fn of listeners) fn()
}

export function toggleTheme(): void {
    set(current === 'dark' ? 'light' : 'dark')
}

export function useTheme(): Theme {
    return useSyncExternalStore(
        (fn) => {
            listeners.add(fn)
            return () => listeners.delete(fn)
        },
        () => current,
        () => 'light',
    )
}
