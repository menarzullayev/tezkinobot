/**
 * Watch progress ("Davom ettirish"). localStorage + server mirror when authed.
 * Scoped by telegram viewer id and active household profile id.
 */
import { useSyncExternalStore } from 'react'
import type { CatalogItem } from './api'
import { authHeaders, viewerId } from './identity'
import { activeProfileId } from './profiles'

/** A server /api/me/resume item = a catalog item plus the stored position/duration. */
type ServerResumeItem = CatalogItem & { position_seconds?: number; duration_seconds?: number | null }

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

const MAX = 24
const MIN_POSITION = 8
const DONE_RATIO = 0.95

function storageKey(): string {
    const vid = viewerId()
    const pid = activeProfileId()
    let key = 'tezkino.resume.v1'
    if (vid) key += `.${vid}`
    if (pid) key += `.p${pid}`
    return key
}

function read(): ResumeItem[] {
    try {
        const raw = localStorage.getItem(storageKey())
        if (!raw) return []
        const parsed = JSON.parse(raw)
        return Array.isArray(parsed) ? (parsed as ResumeItem[]) : []
    } catch {
        return []
    }
}

let cache: ResumeItem[] = []
const listeners = new Set<() => void>()

function emit() {
    for (const fn of listeners) fn()
}

function persist(next: ResumeItem[]) {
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

/** Reload in-memory cache from the current profile's localStorage key. */
export function reloadResumeFromStorage(): void {
    cache = read()
    emit()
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

const RESUME_API = `${import.meta.env.VITE_API_BASE_URL ?? ''}/api/me/resume`

async function serverPut(id: number, position: number, duration: number | null): Promise<void> {
    const h = authHeaders()
    if (!h) return
    try {
        await fetch(`${RESUME_API}/${id}`, {
            method: 'PUT',
            credentials: 'include',
            headers: { ...h, 'Content-Type': 'application/json' },
            body: JSON.stringify({ position_seconds: position, duration_seconds: duration ?? undefined }),
        })
    } catch {
        /* best-effort */
    }
}

export function recordProgress(item: CatalogItem, position: number, duration: number, now: number): void {
    if (!Number.isFinite(position) || position < MIN_POSITION) return
    const without = cache.filter((r) => r.id !== item.id)
    const ratio = duration > 0 ? position / duration : 0
    void serverPut(item.id, Math.round(position), duration > 0 ? Math.round(duration) : null)
    if (duration > 0 && ratio >= DONE_RATIO) {
        if (without.length !== cache.length) persist(without)
        return
    }
    persist([snapshot(item, position, duration, now), ...without].slice(0, MAX))
}

export async function pullResume(now: number): Promise<void> {
    const h = authHeaders()
    if (!h) return
    try {
        const res = await fetch(RESUME_API, { headers: h, credentials: 'include' })
        if (!res.ok) return
        const data = (await res.json()) as { items?: ServerResumeItem[] }
        const items = data.items ?? []
        const merged = [...cache]
        const byId = new Map(merged.map((r, i) => [r.id, i]))
        for (const it of items) {
            const pos = it.position_seconds ?? 0
            const dur = it.duration_seconds ?? 0
            if (dur > 0 && pos / dur >= DONE_RATIO) continue
            const idx = byId.get(it.id)
            if (idx === undefined) {
                merged.unshift(snapshot(it, pos, dur, now))
            } else if (pos > merged[idx]!.position) {
                merged[idx] = { ...merged[idx]!, position: pos, duration: dur || merged[idx]!.duration }
            }
        }
        persist(merged.slice(0, MAX))
        const serverIds = new Set(items.map((i) => i.id))
        for (const r of cache) {
            if (!serverIds.has(r.id)) void serverPut(r.id, Math.round(r.position), r.duration > 0 ? Math.round(r.duration) : null)
        }
    } catch {
        /* best-effort */
    }
}

export function getResume(id: number): ResumeItem | undefined {
    return cache.find((r) => r.id === id)
}

export function resumeSeekTarget(position: number | undefined, duration: number): number | null {
    if (position === undefined || !Number.isFinite(position) || position <= MIN_POSITION) return null
    if (Number.isFinite(duration) && duration > 0 && position >= duration * DONE_RATIO) return null
    return position
}

export function removeResume(id: number): void {
    const next = cache.filter((r) => r.id !== id)
    if (next.length !== cache.length) persist(next)
}

export function useResumeList(): ResumeItem[] {
    return useSyncExternalStore(subscribe, () => cache, () => cache)
}

cache = read()
