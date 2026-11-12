/**
 * Layout "classic" — the warm parchment shell (sidebar + top bar + footer) that Tezkino shipped before the
 * appearance system. Self-contained: it owns its routes, components, pages, fonts and (build-time scoped)
 * stylesheet. Shared logic stays in src/lib.
 */
import { useEffect } from 'react'
import { Routes, Route, Navigate, Link, Outlet } from 'react-router-dom'
// Self-hosted fonts (no CDN — required for the CSP / offline Mini App).
import '@fontsource/manrope/400.css'
import '@fontsource/manrope/500.css'
import '@fontsource/manrope/600.css'
import '@fontsource/manrope/700.css'
import '@fontsource/newsreader/400.css'
import '@fontsource/newsreader/500.css'
import '@fontsource/newsreader/600.css'
// Liquid Glass material layer (ADR-026) first, so component rules in styles.css can still override a token.
import './styles/glass.css'
import './styles.css'
import Layout from './components/Layout'
import BrowsePage from './pages/BrowsePage'
import SearchPage from './pages/SearchPage'
import TitlePage from './pages/TitlePage'
import CodePage from './pages/CodePage'
import FavoritesPage from './pages/FavoritesPage'
import ContinuePage from './pages/ContinuePage'
import LivePage from './pages/LivePage'
import WatchPage from './pages/WatchPage'
import ProfilePage from './pages/ProfilePage'
import { GlassDefs } from './components/GlassDefs'
import { StateView } from './components/StateViews'
import { useServerSync } from '../../lib/useServerSync'
import { initGlass } from '../../lib/glass'

/** Parchment shell (sidebar + top bar + footer) around the browse-family routes. */
function Shell() {
    return (
        <Layout>
            <Outlet />
        </Layout>
    )
}

export default function ClassicLayout() {
    useServerSync() // reconcile favorites/resume with the server when authed (Mini-App); no-op otherwise
    // Liquid Glass: point the specular highlight at the pointer. Scoped to this layout's lifetime; inert on touch,
    // reduced-motion and reduced-transparency.
    useEffect(() => initGlass(), [])
    return (
        <>
            {/* Liquid Glass lenses: document-level SVG defs, only mounted while the classic layout is active. */}
            <GlassDefs />
            <Routes>
                {/* Browse / search / favorites / continue live inside the parchment Layout shell. */}
                <Route element={<Shell />}>
                    <Route path="/" element={<BrowsePage />} />
                    <Route path="/search" element={<SearchPage />} />
                    <Route path="/favorites" element={<FavoritesPage />} />
                    <Route path="/continue" element={<ContinuePage />} />
                    <Route path="/index.html" element={<Navigate to="/" replace />} />
                </Route>

                {/* Immersive / account surfaces render full-bleed, OUTSIDE the Layout shell. */}
                <Route path="/profile" element={<ProfilePage />} />
                <Route path="/title/:id" element={<TitlePage />} />
                <Route path="/watch/:id" element={<WatchPage />} />
                <Route path="/code/:numericId" element={<CodePage />} />
                <Route path="/live" element={<LivePage />} />
                <Route path="/live/zortv" element={<LivePage />} />

                {/* Catch-all AFTER specific routes: a Shell-scoped `*` was swallowing `/watch/:id`. */}
                <Route
                    path="*"
                    element={
                        <div className="content" style={{ padding: 32 }}>
                            <StateView
                                emoji="🎬"
                                title="Sahifa topilmadi"
                                message="Bu havola mavjud emas. Bosh sahifaga qayting."
                                action={
                                    <Link to="/" className="btn btn--ghost">
                                        Bosh sahifa
                                    </Link>
                                }
                            />
                        </div>
                    }
                />
            </Routes>
        </>
    )
}
