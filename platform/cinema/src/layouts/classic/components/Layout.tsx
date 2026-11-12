import { useState, type ReactNode } from 'react'
import Sidebar from './Sidebar'
import TopBar from './TopBar'
import Footer from './Footer'
import BackToTop from './BackToTop'

/** App shell: 248px sidebar + main column (sticky top bar, routed content, footer).
 *  On mobile the sidebar collapses into an off-canvas drawer toggled from the top bar. */
export default function Layout({ children }: { children: ReactNode }) {
    const [menuOpen, setMenuOpen] = useState(false)
    return (
        <div className="app-shell">
            <Sidebar open={menuOpen} onClose={() => setMenuOpen(false)} />
            <main className="main">
                <TopBar onMenu={() => setMenuOpen(true)} />
                {children}
                <Footer />
            </main>
            <BackToTop />
        </div>
    )
}
