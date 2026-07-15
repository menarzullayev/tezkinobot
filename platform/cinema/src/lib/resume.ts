/**
 * Client-only watch progress ("Davom ettirish"). There is no server-side resume yet, so
 * the inline player reports progress here and the Continue page reads it back. We keep a
 * light snapshot of each title (enough to render its poster) plus the last position, so the
 * list survives reloads without a catalog round-trip. Deliberately UI-only, per device.
 */
import { useSyncExternalStore } from 'react'
import type { CatalogItem } from './api'

export interface ResumeItem {
    id: number
    numeric_id: number
    custom_code: string | null
    title: string
    content_type: CatalogItem['content_type']
    genre: string | null
    release_year: number | null
    rating: number | null
    file_type: string | null
    poster_url?: string | null
    /** Seconds watched. */
    position: number
    /** Total seconds (0 when the browser hasn't reported a duration). */
    duration: number
    /** ms epoch of the last update — the list is ordered by this, newest first. */
    updatedAt: number
}

const KEY = 'tezkino.resume.v1'
const MAX = 24 // cap the list length
const MIN_POSITION = 8 // ignore the first few seconds (accidental opens)
const DONE_RATIO = 0.95 // ≥95% watched → treat as finished, drop from Continue

function read(): ResumeItem[] {
    try {
        const raw = localStorage.getItem(KEY)
        if (!raw) return []
        const parsed = JSON.parse(raw)
        return Array.isArray(parsed) ? (parsed as ResumeItem[]) : []
    } catch {
        return []
    }
}

let cache: ResumeItem[] = read()
const listeners = new Set<() => void>()

function emit() {
    for (const fn of listeners) fn()
}

function persist(next: ResumeItem[]) {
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

function snapshot(item: CatalogItem, position: number, duration: number, updatedAt: number): ResumeItem {
    return {
        id: item.id,
        numeric_id: item.numeric_id,
        custom_code: item.custom_code,
        title: item.title,
        content_type: item.content_type,
        genre: item.genre,
        release_year: item.release_year,
        rating: item.rating,
        file_type: item.file_type,
        poster_url: item.poster_url ?? null,
        position,
        duration,
        updatedAt,
    }
}

/**
 * Record playback progress for a title. Ignores the first few seconds; once a title is
 * ≥95% watched it is removed from Continue. The entry is moved to the front (most recent).
 * `now` is injected by the caller (Date.now()) to keep this module side-effect-light.
 */
export function recordProgress(item: CatalogItem, position: number, duration: number, now: number): void {
    if (!Number.isFinite(position) || position < MIN_POSITION) return
    const without = cache.filter((r) => r.id !== item.id)
    const ratio = duration > 0 ? position / duration : 0
    if (duration > 0 && ratio >= DONE_RATIO) {
        if (without.length !== cache.length) persist(without)
        return
    }
    persist([snapshot(item, position, duration, now), ...without].slice(0, MAX))
}

/** Remove a title from Continue (e.g. a manual "dismiss"). */
export function removeResume(id: number): void {
    const next = cache.filter((r) => r.id !== id)
    if (next.length !== cache.length) persist(next)
}

/** Reactive Continue list, newest first. */
export function useResumeList(): ResumeItem[] {
    return useSyncExternalStore(subscribe, () => cache, () => cache)
}
