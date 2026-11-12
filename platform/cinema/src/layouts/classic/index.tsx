/**
 * Layout "classic" — the warm parchment shell (sidebar + top bar + footer) that Tezkino shipped before the
 * appearance system. Self-contained: it owns its routes, components, pages, fonts and (build-time scoped)
 * stylesheet. Shared logic stays in src/lib.
 */
import { Routes, Route, Navigate, Link, Outlet } from 'react-router-dom'
// Self-hosted fonts (no CDN — required for the CSP / offline Mini App).
import '@fontsource/manrope/400.css'
import '@fontsource/manrope/500.css'
import '@fontsource/manrope/600.css'
import '@fontsource/manrope/700.css'
import '@fontsource/newsreader/400.css'
import '@fontsource/newsreader/500.css'
import '@fontsource/newsreader/600.css'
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
    return (
        <Routes>
            {/* Browse / search / favorites / continue live inside the parchment Layout shell. */}
            <Route element={<Shell />}>
                <Route path="/" element={<BrowsePage />} />
                <Route path="/search" element={<SearchPage />} />
                <Route path="/favorites" element={<FavoritesPage />} />
                <Route path="/continue" element={<ContinuePage />} />
                <Route path="/index.html" element={<Navigate to="/" replace />} />
                <Route
                    path="*"
                    element={
                        <div className="content">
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
            </Route>

            {/* Immersive surfaces render full-bleed, OUTSIDE the Layout shell. */}
            <Route path="/title/:id" element={<TitlePage />} />
            <Route path="/code/:numericId" element={<CodePage />} />
            <Route path="/live" element={<LivePage />} />
            <Route path="/live/zortv" element={<LivePage />} />
        </Routes>
    )
}
