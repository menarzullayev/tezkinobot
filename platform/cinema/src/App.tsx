import { Routes, Route, Navigate } from 'react-router-dom'
import Layout from './components/Layout'
import BrowsePage from './pages/BrowsePage'
import SearchPage from './pages/SearchPage'
import TitlePage from './pages/TitlePage'
import CodePage from './pages/CodePage'
import { StateView } from './components/StateViews'

export default function App() {
    return (
        <Layout>
            <Routes>
                <Route path="/" element={<BrowsePage />} />
                <Route path="/search" element={<SearchPage />} />
                <Route path="/title/:id" element={<TitlePage />} />
                <Route path="/code/:numericId" element={<CodePage />} />
                <Route
                    path="*"
                    element={
                        <div className="container">
                            <StateView
                                emoji="🎬"
                                title="Sahifa topilmadi"
                                message="Bu havola mavjud emas. Bosh sahifaga qayting."
                            />
                        </div>
                    }
                />
                <Route path="/index.html" element={<Navigate to="/" replace />} />
            </Routes>
        </Layout>
    )
}
