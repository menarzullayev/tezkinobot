import { useEffect } from 'react'
import { hasIdentity } from './identity'
import { pullFavorites } from './favorites'
import { pullResume } from './resume'

/**
 * EP-2: on mount, reconcile the local favorites/resume lists with the server ONCE — but only when the viewer
 * is authed (Telegram Mini-App initData). Anonymous browsers keep their purely-local lists (this is a no-op).
 * Best-effort: any failure leaves the local UX untouched.
 */
export function useServerSync(): void {
    useEffect(() => {
        if (!hasIdentity()) return
        void pullFavorites()
        void pullResume(Date.now())
    }, [])
}
