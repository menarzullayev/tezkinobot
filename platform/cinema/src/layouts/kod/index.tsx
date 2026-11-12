// Self-hosted fonts (no CDN: CSP / offline Mini App). JetBrains Mono is this layout's display voice
// (kiosk / ticket type on a tabular grid); Manrope carries body prose.
import '@fontsource/jetbrains-mono/400.css'
import '@fontsource/jetbrains-mono/500.css'
import '@fontsource/jetbrains-mono/700.css'
import '@fontsource/manrope/400.css'
import '@fontsource/manrope/500.css'
import '@fontsource/manrope/600.css'
import '@fontsource/manrope/700.css'
import './styles.css'
import { Routes, Route, Navigate, Link, Outlet } from 'react-router-dom'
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

/** Kiosk shell (fascia + column + plate) around the browse-family routes. */
function Shell() {
    return (
        <Layout>
            <Outlet />
        </Layout>
    )
}

export default function Layout_kod() {
    useServerSync() // EP-2: reconcile favorites/resume with the server when authed (Mini-App); no-op otherwise
    return (
        <Routes>
            {/* Browse / search / favorites / continue live inside the kiosk shell. */}
            <Route element={<Shell />}>
                <Route path="/" element={<BrowsePage />} />
                <Route path="/search" element={<SearchPage />} />
                <Route path="/favorites" element={<FavoritesPage />} />
                <Route path="/continue" element={<ContinuePage />} />
                <Route path="/index.html" element={<Navigate to="/" replace />} />
                <Route
                    path="*"
                    element={
                        <div className="col">
                            <StateView
                                title="Bunday sahifa yo‘q"
                                message="Havola mavjud emas. Kod bilan kelgan bo‘lsangiz, uni bosh sahifada kiriting."
                                action={
                                    <Link to="/" className="btn btn--primary">
                                        Kod kiritish
                                    </Link>
                                }
                            />
                        </div>
                    }
                />
            </Route>

            {/* The ticket + the screening render full-bleed, OUTSIDE the kiosk shell. */}
            <Route path="/title/:id" element={<TitlePage />} />
            <Route path="/code/:numericId" element={<CodePage />} />
            <Route path="/live" element={<LivePage />} />
            <Route path="/live/zortv" element={<LivePage />} />
        </Routes>
    )
}
