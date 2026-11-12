/**
 * Layout "afisha" (Concept A) — a poster hall on a single dark canvas: a 56px top bar over full-bleed content,
 * no sidebar, filters in a sheet. Self-contained: own routes, components, pages, fonts and (build-time scoped)
 * stylesheet. Shared logic stays in src/lib; the lib files Concept A changed live in ./lib.
 */
import { Routes, Route, Navigate, Link, Outlet } from 'react-router-dom'
// Self-hosted fonts (no CDN — required for the CSP / offline Mini App).
// Archivo's `standard` build carries BOTH the wght and wdth axes; the wdth axis is what
// gives us "Archivo Condensed" for display type (--display-width in styles.css).
import '@fontsource-variable/archivo/standard.css'
import '@fontsource/manrope/400.css'
import '@fontsource/manrope/500.css'
import '@fontsource/manrope/600.css'
import '@fontsource/manrope/700.css'
import '@fontsource/jetbrains-mono/500.css'
import './styles.css'
import Layout from './components/Layout'
import BrowsePage from './pages/BrowsePage'
import SearchPage from './pages/SearchPage'
import TitlePage from './pages/TitlePage'
import CodePage from './pages/CodePage'
import FavoritesPage from './pages/FavoritesPage'
import ContinuePage from './pages/ContinuePage'
import LivePage from './pages/LivePage'
import { StateView } from './components/StateViews'
import { useServerSync } from '../../lib/useServerSync'

/** Top bar + footer shell around the browse-family routes. */
function Shell() {
    return (
        <Layout>
            <Outlet />
        </Layout>
    )
}

export default function AfishaLayout() {
    useServerSync() // EP-2: reconcile favorites/resume with the server when authed (Mini-App); no-op otherwise
    return (
        <Routes>
            {/* Browse / search / favorites / continue live inside the Layout shell. */}
            <Route element={<Shell />}>
                <Route path="/" element={<BrowsePage />} />
                <Route path="/search" element={<SearchPage />} />
                <Route path="/favorites" element={<FavoritesPage />} />
                <Route path="/continue" element={<ContinuePage />} />
                <Route path="/index.html" element={<Navigate to="/" replace />} />
                <Route
                    path="*"
                    element={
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
                    }
                />
            </Route>

            {/* Immersive surfaces render full-bleed, OUTSIDE the Layout shell. */}
            <Route path="/title/:id" element={<TitlePage />} />
            <Route path="/code/:numericId" element={<CodePage />} />
            <Route path="/live" element={<LivePage />} />
            <Route path="/live/zortv" element={<LivePage />} />
        </Routes>
    )
}
