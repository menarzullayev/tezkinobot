/**
 * Watch progress ("Davom ettirish"). The inline player reports progress here and the Continue page reads it
 * back. Persisted to localStorage per device; when the viewer is authed (Telegram Mini-App) it ALSO mirrors to
 * the server (EP-2) so resume follows the user across devices. Anonymous → purely local; server calls are no-ops.
 */
import { useSyncExternalStore } from 'react'
import type { CatalogItem } from './api'
import { authHeaders, viewerId } from './identity'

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

// Namespaced by the Telegram user id when authed (EP-2 review N1) so shared-device accounts don't mix; anonymous
// uses the bare key. Resolved at load (account switch = page reload).
const KEY = `tezkino.resume.v1${viewerId() ? `.${viewerId()}` : ''}`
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

// Server mirror (EP-2). Best-effort; failures never block the local UX. No-op when anonymous.
const RESUME_API = `${import.meta.env.VITE_API_BASE_URL ?? ''}/api/me/resume`

async function serverPut(id: number, position: number, duration: number | null): Promise<void> {
    const h = authHeaders()
    if (!h) return
    try {
        await fetch(`${RESUME_API}/${id}`, {
            method: 'PUT',
            headers: { ...h, 'Content-Type': 'application/json' },
            body: JSON.stringify({ position_seconds: position, duration_seconds: duration ?? undefined }),
        })
    } catch {
        /* best-effort */
    }
}

/**
 * Record playback progress for a title. Ignores the first few seconds; once a title is
 * ≥95% watched it is removed from Continue. The entry is moved to the front (most recent).
 * `now` is injected by the caller (Date.now()) to keep this module side-effect-light.
 * When authed, the latest position/duration is mirrored to the server (cross-device resume).
 */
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

/**
 * Pull server resume (authed only) and merge into the local list: unseen items are added, higher server
 * progress wins on conflicts, finished (≥95%) items are skipped, and local-only entries are pushed up. No-op
 * when anonymous. `now` is injected for the merged entries' ordering timestamp.
 */
export async function pullResume(now: number): Promise<void> {
    const h = authHeaders()
    if (!h) return
    try {
        const res = await fetch(RESUME_API, { headers: h })
        if (!res.ok) return
        const data = (await res.json()) as { items?: ServerResumeItem[] }
        const items = data.items ?? []
        const merged = [...cache]
        const byId = new Map(merged.map((r, i) => [r.id, i]))
        for (const it of items) {
            const pos = it.position_seconds ?? 0
            const dur = it.duration_seconds ?? 0
            if (dur > 0 && pos / dur >= DONE_RATIO) continue // finished on server → don't resurrect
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

/** The stored resume entry for a title, or undefined when there's nothing to resume. */
export function getResume(id: number): ResumeItem | undefined {
    return cache.find((r) => r.id === id)
}

/**
 * Seek target (seconds) for an INITIAL open, or null when resuming isn't worthwhile.
 * Kept pure (no storage access) so the thresholds are unit-testable: skips trivial opens
 * (≤ MIN_POSITION) and near-finished positions (≥ DONE_RATIO of a known duration). `duration`
 * is the live <video> metadata value; when it's unknown (0) only the lower bound applies.
 */
export function resumeSeekTarget(position: number | undefined, duration: number): number | null {
    if (position === undefined || !Number.isFinite(position) || position <= MIN_POSITION) return null
    if (Number.isFinite(duration) && duration > 0 && position >= duration * DONE_RATIO) return null
    return position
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
