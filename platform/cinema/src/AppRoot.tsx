import { Suspense, lazy, useEffect, useMemo } from 'react'
import { Route, Routes, useNavigate } from 'react-router-dom'
import AppearancePicker from './components/AppearancePicker'
import { LAYOUT_LOADERS } from './layouts'
import { openAppearancePicker, pullAppearance, useAppearance } from './lib/appearance'
import { SKINS } from './skins/registry'

/** `/appearance` deep link (e.g. from the bot): open the picker over the home page. */
function AppearanceRoute() {
    const navigate = useNavigate()
    useEffect(() => {
        navigate('/', { replace: true })
        // Wait one tick so the home layout is mounted before the dialog takes focus.
        const t = window.setTimeout(openAppearancePicker, 0)
        return () => window.clearTimeout(t)
    }, [navigate])
    return null
}

function Splash() {
    return <div role="status" aria-live="polite" style={{ minHeight: '100vh' }} />
}

/**
 * Root of the cinema SPA: mounts the chosen layout (code-split, only the active one is fetched), loads the chosen
 * skin's stylesheet on demand, syncs the choice with the server for a signed-in viewer, and hosts the one shared
 * appearance dialog. See docs/design/2026-11-13-appearance-system.md.
 */
export default function AppRoot() {
    const { layout, skin } = useAppearance()

    useEffect(() => {
        void pullAppearance()
    }, [])

    // Skin CSS is lazy; every skin rule is scoped by [data-skin=…], so files of skins that are not active stay inert.
    useEffect(() => {
        const meta = SKINS.find((s) => s.id === skin)
        void meta?.load?.()
    }, [skin])

    const Layout = useMemo(() => lazy(() => LAYOUT_LOADERS[layout]()), [layout])

    return (
        <>
            <Suspense fallback={<Splash />}>
                <Routes>
                    <Route path="/appearance" element={<AppearanceRoute />} />
                    <Route path="*" element={<Layout />} />
                </Routes>
            </Suspense>
            <AppearancePicker />
        </>
    )
}
