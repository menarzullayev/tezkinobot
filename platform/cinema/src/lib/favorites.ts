/**
 * Client-only favorites ("Sevimlilar"). There is no backend list yet, so the fav
 * heart persists to localStorage and the Sevimlilar page reads back from it. We keep
 * a light snapshot of each title (enough to render its poster) so the list works
 * offline without a catalog round-trip. This is deliberately UI-only.
 */
import { useSyncExternalStore } from 'react'
import type { CatalogItem } from './api'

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

const KEY = 'tezkino.favorites.v1'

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

/** Add or remove a title from favorites. */
export function toggleFavorite(item: CatalogItem): void {
    persist(isFavorite(item.id) ? cache.filter((f) => f.id !== item.id) : [fromItem(item), ...cache])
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
