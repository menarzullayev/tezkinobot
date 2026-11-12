import { useState, type ReactNode } from 'react'
import TopBar from './TopBar'
import Footer from './Footer'
import FilterSheet from './FilterSheet'
import BackToTop from './BackToTop'

/** App shell: a 56px bar over full-bleed content. No sidebar — the page is posters. */
export default function Layout({ children }: { children: ReactNode }) {
    const [filterOpen, setFilterOpen] = useState(false)
    return (
        <div className="app">
            <TopBar onOpenFilter={() => setFilterOpen(true)} />
            <main className="app__main">{children}</main>
            <Footer />
            {filterOpen && <FilterSheet onClose={() => setFilterOpen(false)} />}
            <BackToTop />
        </div>
    )
}
