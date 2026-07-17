import type { ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import SearchBar from './SearchBar'

/** App shell: sticky header with brand + inline search, and a footer. */
export default function Layout({ children }: { children: ReactNode }) {
    const navigate = useNavigate()

    const goSearch = (query: string) => {
        if (query) navigate(`/search?q=${encodeURIComponent(query)}`)
    }

    return (
        <div className="shell">
            <header className="site-header">
                <div className="container site-header__inner">
                    <Link to="/" className="brand" aria-label="Tezkino bosh sahifa">
                        <span className="brand__mark" aria-hidden="true">
                            <svg viewBox="0 0 24 24" fill="currentColor">
                                <path d="M8 5v14l11-7z" />
                            </svg>
                        </span>
                        Tezkino
                    </Link>
                    <div className="site-header__spacer" />
                    <div className="header-search">
                        <SearchBar compact onSubmit={goSearch} />
                    </div>
                </div>
            </header>

            <main>{children}</main>

            <footer className="site-footer">
                <div className="container site-footer__inner">
                    <span>Tezkino — o'zbek tilida tarjima kinoteatr</span>
                    <span>Katalog ommaviy · tomosha bot orqali</span>
                </div>
            </footer>
        </div>
    )
}
