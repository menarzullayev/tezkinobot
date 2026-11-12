import type { ReactNode } from 'react'
import TopBar from './TopBar'
import Footer from './Footer'

/**
 * App shell for the catalogue routes: top bar, page, colophon.
 *
 * There is no navigation sidebar. The left rail belongs to the browse page and
 * is a filter instrument, not a menu — sections live in the top bar instead.
 */
export default function Layout({ children }: { children: ReactNode }) {
    return (
        <div className="app">
            {/* The finding aid sits between the bar and the grid, so give the
                keyboard a way past it. */}
            <a className="skip" href="#natijalar">
                Natijalarga o'tish
            </a>
            <TopBar />
            {children}
            <Footer />
        </div>
    )
}
