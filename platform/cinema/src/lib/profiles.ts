/**
 * Household viewer profiles (/api/me/profiles). Active profile scopes favorites + resume.
 */
import { useSyncExternalStore } from 'react'
import { api } from './api'
import { hasIdentity } from './identity'

export interface ViewerProfile {
    id: number
    name: string
    color: string
    is_kids: boolean
    is_active: boolean
    created_at: string | null
}

export interface ProfilesPayload {
    active_profile_id: number | null
    max_profiles: number
    colors: string[]
    items: ViewerProfile[]
}

let cache: ProfilesPayload | null = null
let probed = false
const listeners = new Set<() => void>()

function emit() {
    for (const fn of listeners) fn()
}

function setCache(next: ProfilesPayload | null) {
    cache = next
    probed = true
    emit()
}

/** Active profile id for localStorage namespacing (null when anonymous / not yet loaded). */
export function activeProfileId(): number | null {
    return cache?.active_profile_id ?? null
}

export function knownProfiles(): ProfilesPayload | null {
    return cache
}

export function getActiveProfile(): ViewerProfile | null {
    if (!cache?.active_profile_id) return null
    return cache.items.find((p) => p.id === cache!.active_profile_id) ?? null
}

export async function pullProfiles(): Promise<ProfilesPayload | null> {
    if (!hasIdentity()) {
        setCache(null)
        return null
    }
    try {
        const { data } = await api.get<ProfilesPayload>('/me/profiles')
        setCache(data)
        return data
    } catch {
        setCache(null)
        return null
    }
}

export async function createProfile(body: {
    name: string
    color?: string
    is_kids?: boolean
}): Promise<ProfilesPayload> {
    const { data } = await api.post<ProfilesPayload & { profile: ViewerProfile }>('/me/profiles', body)
    setCache({
        active_profile_id: data.active_profile_id,
        max_profiles: data.max_profiles,
        colors: data.colors,
        items: data.items,
    })
    return data
}

export async function patchProfile(
    id: number,
    body: { name?: string; color?: string; is_kids?: boolean },
): Promise<ProfilesPayload> {
    const { data } = await api.patch<ProfilesPayload>(`/me/profiles/${id}`, body)
    setCache(data)
    return data
}

export async function removeProfile(id: number): Promise<ProfilesPayload> {
    const { data } = await api.delete<ProfilesPayload>(`/me/profiles/${id}`)
    setCache(data)
    return data
}

export async function activateProfile(id: number): Promise<ProfilesPayload> {
    const { data } = await api.post<ProfilesPayload>(`/me/profiles/${id}/activate`)
    setCache(data)
    return data
}

export function useProfiles(): ProfilesPayload | null {
    return useSyncExternalStore(
        (fn) => {
            listeners.add(fn)
            return () => listeners.delete(fn)
        },
        () => cache,
        () => null,
    )
}

export function useActiveProfile(): ViewerProfile | null {
    return useSyncExternalStore(
        (fn) => {
            listeners.add(fn)
            return () => listeners.delete(fn)
        },
        () => getActiveProfile(),
        () => null,
    )
}

/** Clear cached profiles on logout. */
export function clearProfilesCache(): void {
    setCache(null)
    probed = false
}

export function profilesProbed(): boolean {
    return probed
}
