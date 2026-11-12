import CommandBar from '../components/CommandBar'
import ForYouBoard from '../components/ForYouBoard'
import CatalogBoard from '../components/CatalogBoard'

/**
 * Browse — the kiosk itself.
 *
 * No hero. The page's whole spine is one command line, because the visitor arriving from a reel is
 * already holding the only query that matters. The catalog underneath is present and complete, but
 * deliberately secondary: rows on a board, not a shop window.
 */
export default function BrowsePage() {
    return (
        <div className="col">
            <CommandBar />
            <ForYouBoard />
            <CatalogBoard />
        </div>
    )
}
