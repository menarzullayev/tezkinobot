import { Routes, Route, Navigate, Link } from 'react-router-dom'
import Layout from './components/Layout'
import BrowsePage from './pages/BrowsePage'
import SearchPage from './pages/SearchPage'
import TitlePage from './pages/TitlePage'
import CodePage from './pages/CodePage'
import FavoritesPage from './pages/FavoritesPage'
import ContinuePage from './pages/ContinuePage'
import { StateView } from './components/StateViews'

export default function App() {
    return (
        <Layout>
            <Routes>
                <Route path="/" element={<BrowsePage />} />
                <Route path="/search" element={<SearchPage />} />
                <Route path="/favorites" element={<FavoritesPage />} />
                <Route path="/continue" element={<ContinuePage />} />
                <Route path="/title/:id" element={<TitlePage />} />
                <Route path="/code/:numericId" element={<CodePage />} />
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
            </Routes>
        </Layout>
    )
}
