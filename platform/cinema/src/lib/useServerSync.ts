import { useEffect } from 'react'
import { currentWebUser } from './webSession'
import { hasIdentity } from './identity'
import { pullFavorites, reloadFavoritesFromStorage } from './favorites'
import { pullResume, reloadResumeFromStorage } from './resume'
import { pullProfiles } from './profiles'

/**
 * On mount: probe web session, load profiles, then reconcile favorites/resume with the server.
 * Anonymous browsers keep purely-local lists.
 */
export function useServerSync(): void {
    useEffect(() => {
        let cancelled = false
        ;(async () => {
            await currentWebUser()
            if (cancelled || !hasIdentity()) return
            await pullProfiles()
            if (cancelled) return
            reloadFavoritesFromStorage()
            reloadResumeFromStorage()
            void pullFavorites()
            void pullResume(Date.now())
        })()
        return () => {
            cancelled = true
        }
    }, [])
}

/** After profile switch / login — reload local caches and pull server lists for the active profile. */
export async function syncLibraryForActiveProfile(): Promise<void> {
    reloadFavoritesFromStorage()
    reloadResumeFromStorage()
    await Promise.all([pullFavorites(), pullResume(Date.now())])
}
