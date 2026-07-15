import type { ReactNode } from 'react'
import Sidebar from './Sidebar'
import TopBar from './TopBar'
import Footer from './Footer'

/** App shell: 248px sidebar + main column (sticky top bar, routed content, footer). */
export default function Layout({ children }: { children: ReactNode }) {
    return (
        <div className="app-shell">
            <Sidebar />
            <main className="main">
                <TopBar />
                {children}
                <Footer />
            </main>
        </div>
    )
}
