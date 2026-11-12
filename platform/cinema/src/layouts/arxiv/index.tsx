// Self-hosted fonts (no CDN: CSP / offline Mini App). Cyrillic subsets are loaded too: a large share of
// the catalogue is Russian.
import '@fontsource/ibm-plex-sans/400.css'
import '@fontsource/ibm-plex-sans/500.css'
import '@fontsource/ibm-plex-sans/600.css'
import '@fontsource/ibm-plex-sans/700.css'
import '@fontsource/ibm-plex-sans/cyrillic-400.css'
import '@fontsource/ibm-plex-sans/cyrillic-500.css'
import '@fontsource/ibm-plex-sans/cyrillic-600.css'
import '@fontsource/ibm-plex-mono/400.css'
import '@fontsource/ibm-plex-mono/500.css'
import '@fontsource/ibm-plex-mono/600.css'
import '@fontsource/ibm-plex-mono/cyrillic-500.css'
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

/** The catalogue shell (top bar + colophon) around the browse-family routes. */
function Shell() {
    return (
        <Layout>
            <Outlet />
        </Layout>
    )
}

export default function Layout_arxiv() {
    useServerSync() // EP-2: reconcile favorites/resume with the server when authed (Mini-App); no-op otherwise
    return (
        <Routes>
            {/* Browse / search / favorites / continue live inside the catalogue shell. */}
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
                            level={1}
                            mark="404"
                            title="Sahifa topilmadi"
                            text="Bu havola arxivda mavjud emas."
                            action={
                                <Link to="/" className="btn btn--primary">
                                    Katalogga qaytish
                                </Link>
                            }
                        />
                    }
                />
            </Route>

            {/* The dossier and the live surface render full-bleed, OUTSIDE the shell. */}
            <Route path="/title/:id" element={<TitlePage />} />
            <Route path="/code/:numericId" element={<CodePage />} />
            <Route path="/live" element={<LivePage />} />
            <Route path="/live/zortv" element={<LivePage />} />
        </Routes>
    )
}
