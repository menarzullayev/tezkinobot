import { Link } from 'react-router-dom'
import type { CatalogItem } from '../../../lib/api'
import { useFavorites, type FavItem } from '../../../lib/favorites'
import ArchiveGrid from '../components/ArchiveGrid'
import { StateView } from '../components/StateViews'

/** Rebuild a CatalogItem good enough for the card from the stored favorite snapshot. */
function toCatalogItem(f: FavItem): CatalogItem {
    return {
        id: f.id,
        content_type: f.content_type,
        numeric_id: f.id,
        custom_code: null,
        title: f.title,
        description: null,
        file_type: f.file_type,
        rating: f.rating,
        views_count: 0,
        genre: f.genre,
        release_year: f.release_year,
        country: null,
        thumbnail_file_id: null,
        language: '',
        is_published: true,
        poster_url: f.poster_url ?? null,
    }
}

/** /favorites — the client-only "Sevimlilar" shelf backed by localStorage. */
export default function FavoritesPage() {
    const favorites = useFavorites()

    return (
        <div className="page" id="natijalar">
            <div className="page__head">
                <h1 className="page__title">Sevimlilar</h1>
                {favorites.length > 0 && <span className="page__count">{favorites.length} ta</span>}
            </div>

            {favorites.length === 0 ? (
                <StateView
                    mark="bo'sh javon"
                    title="Sevimlilar bo‘sh"
                    text="Kartochkadagi xatcho‘p tugmasi orqali filmlarni shu yerga qo‘shing."
                    action={
                        <Link to="/" className="btn btn--primary">
                            Katalogga qaytish
                        </Link>
                    }
                />
            ) : (
                <ArchiveGrid
                    items={favorites.map(toCatalogItem)}
                    hasMore={false}
                    loadingMore={false}
                    onMore={() => {}}
                />
            )}
        </div>
    )
}
