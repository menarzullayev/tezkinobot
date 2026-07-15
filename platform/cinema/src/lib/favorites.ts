/**
 * Client-only favorites ("Sevimlilar"). There is no backend list yet, so the fav
 * heart persists to localStorage and the Sevimlilar page reads back from it. We keep
 * a light snapshot of each title (enough to render its poster) so the list works
 * offline without a catalog round-trip. This is deliberately UI-only.
 */
import { useSyncExternalStore } from 'react'
import type { CatalogItem } from './api'
import { authHeaders, viewerId } from './identity'

// Server mirror (EP-2). When the viewer is authed (Telegram Mini-App), favorites also persist server-side so
// they follow the user across devices/surfaces. Anonymous (plain browser) → these are no-ops and the list stays
// purely local. All server calls are best-effort: a failure never blocks the local (source-of-truth-when-anon) UX.
const FAV_API = `${import.meta.env.VITE_API_BASE_URL ?? ''}/api/me/favorites`

async function serverAdd(id: number): Promise<void> {
    const h = authHeaders()
    if (!h) return
    try {
        await fetch(FAV_API, { method: 'POST', headers: { ...h, 'Content-Type': 'application/json' }, body: JSON.stringify({ content_id: id }) })
    } catch {
        /* best-effort */
    }
}

async function serverRemove(id: number): Promise<void> {
    const h = authHeaders()
    if (!h) return
    try {
        await fetch(`${FAV_API}/${id}`, { method: 'DELETE', headers: h })
    } catch {
        /* best-effort */
    }
}

export interface FavItem {
    id: number
    title: string
    content_type: CatalogItem['content_type']
    genre: string | null
    release_year: number | null
    rating: number | null
    file_type: string | null
    poster_url?: string | null
}

// Namespaced by the Telegram user id when authed (EP-2 review N1) so two accounts on one shared device keep
// separate local lists; anonymous browsing uses the bare key. Resolved at load (account switch = page reload).
const KEY = `tezkino.favorites.v1${viewerId() ? `.${viewerId()}` : ''}`

function read(): FavItem[] {
    try {
        const raw = localStorage.getItem(KEY)
        if (!raw) return []
        const parsed = JSON.parse(raw)
        return Array.isArray(parsed) ? (parsed as FavItem[]) : []
    } catch {
        return []
    }
}

let cache: FavItem[] = read()
const listeners = new Set<() => void>()

function emit() {
    for (const fn of listeners) fn()
}

function persist(next: FavItem[]) {
    cache = next
    try {
        localStorage.setItem(KEY, JSON.stringify(next))
    } catch {
        /* storage full / disabled — keep the in-memory copy */
    }
    emit()
}

function subscribe(fn: () => void): () => void {
    listeners.add(fn)
    return () => listeners.delete(fn)
}

export function isFavorite(id: number): boolean {
    return cache.some((f) => f.id === id)
}

function fromItem(item: CatalogItem): FavItem {
    return {
        id: item.id,
        title: item.title,
        content_type: item.content_type,
        genre: item.genre,
        release_year: item.release_year,
        rating: item.rating,
        file_type: item.file_type,
        poster_url: item.poster_url ?? null,
    }
}

/** Add or remove a title from favorites (mirrored to the server when authed). */
export function toggleFavorite(item: CatalogItem): void {
    const wasFav = isFavorite(item.id)
    persist(wasFav ? cache.filter((f) => f.id !== item.id) : [fromItem(item), ...cache])
    if (wasFav) void serverRemove(item.id)
    else void serverAdd(item.id)
}

/**
 * Pull the server favorites (authed only) and merge with the local list: server items missing locally are added,
 * and local-only items are pushed up (one-time reconcile of anonymous → authed). No-op when anonymous.
 */
export async function pullFavorites(): Promise<void> {
    const h = authHeaders()
    if (!h) return
    try {
        const res = await fetch(FAV_API, { headers: h })
        if (!res.ok) return
        const data = (await res.json()) as { items?: CatalogItem[] }
        const serverItems = data.items ?? []
        const serverIds = new Set(serverItems.map((i) => i.id))
        const localIds = new Set(cache.map((f) => f.id))
        const merged = [...cache]
        for (const it of serverItems) if (!localIds.has(it.id)) merged.unshift(fromItem(it))
        persist(merged)
        for (const f of cache) if (!serverIds.has(f.id)) void serverAdd(f.id) // push local-only up
    } catch {
        /* best-effort */
    }
}

/** Reactive full favorites list. */
export function useFavorites(): FavItem[] {
    return useSyncExternalStore(subscribe, () => cache, () => cache)
}

/** Reactive membership check for a single id (drives the heart icon). */
export function useIsFavorite(id: number): boolean {
    return useSyncExternalStore(
        subscribe,
        () => cache.some((f) => f.id === id),
        () => false,
    )
}
