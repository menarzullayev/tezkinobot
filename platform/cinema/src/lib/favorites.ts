/**
 * Favorites ("Sevimlilar") — localStorage + server mirror when authed.
 * Scoped by telegram viewer id and active household profile id.
 */
import { useSyncExternalStore } from 'react'
import type { CatalogItem } from './api'
import { authHeaders, viewerId } from './identity'
import { activeProfileId } from './profiles'

const FAV_API = `${import.meta.env.VITE_API_BASE_URL ?? ''}/api/me/favorites`

function storageKey(): string {
    const vid = viewerId()
    const pid = activeProfileId()
    let key = 'tezkino.favorites.v1'
    if (vid) key += `.${vid}`
    if (pid) key += `.p${pid}`
    return key
}

async function serverAdd(id: number): Promise<void> {
    const h = authHeaders()
    if (!h) return
    try {
        await fetch(FAV_API, {
            method: 'POST',
            credentials: 'include',
            headers: { ...h, 'Content-Type': 'application/json' },
            body: JSON.stringify({ content_id: id }),
        })
    } catch {
        /* best-effort */
    }
}

async function serverRemove(id: number): Promise<void> {
    const h = authHeaders()
    if (!h) return
    try {
        await fetch(`${FAV_API}/${id}`, { method: 'DELETE', credentials: 'include', headers: h })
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

function read(): FavItem[] {
    try {
        const raw = localStorage.getItem(storageKey())
        if (!raw) return []
        const parsed = JSON.parse(raw)
        return Array.isArray(parsed) ? (parsed as FavItem[]) : []
    } catch {
        return []
    }
}

let cache: FavItem[] = []
const listeners = new Set<() => void>()

function emit() {
    for (const fn of listeners) fn()
}

function persist(next: FavItem[]) {
    cache = next
    try {
        localStorage.setItem(storageKey(), JSON.stringify(next))
    } catch {
        /* storage full / disabled — keep the in-memory copy */
    }
    emit()
}

function subscribe(fn: () => void): () => void {
    listeners.add(fn)
    return () => listeners.delete(fn)
}

/** Reload in-memory cache from the current profile's localStorage key (after profile switch / login). */
export function reloadFavoritesFromStorage(): void {
    cache = read()
    emit()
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
 * Pull the server favorites (authed only) and merge with the local list.
 */
export async function pullFavorites(): Promise<void> {
    const h = authHeaders()
    if (!h) return
    try {
        const res = await fetch(FAV_API, { headers: h, credentials: 'include' })
        if (!res.ok) return
        const data = (await res.json()) as { items?: CatalogItem[] }
        const serverItems = data.items ?? []
        const serverIds = new Set(serverItems.map((i) => i.id))
        const localIds = new Set(cache.map((f) => f.id))
        const merged = [...cache]
        for (const it of serverItems) if (!localIds.has(it.id)) merged.unshift(fromItem(it))
        persist(merged)
        for (const f of cache) if (!serverIds.has(f.id)) void serverAdd(f.id)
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

// Initial hydrate for anonymous / pre-profile key.
cache = read()
