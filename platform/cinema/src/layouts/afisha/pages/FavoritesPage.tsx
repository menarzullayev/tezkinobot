import { Link } from 'react-router-dom'
import type { CatalogItem } from '../../../lib/api'
import { useFavorites, type FavItem } from '../../../lib/favorites'
import PosterCard from '../components/PosterCard'
import { StateView } from '../components/StateViews'

/** Rebuild a CatalogItem good enough for the poster from the stored favorite snapshot. */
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

/** /favorites — the client-only "Sevimlilar" list backed by localStorage. */
export default function FavoritesPage() {
    const favorites = useFavorites()

    if (favorites.length === 0) {
        return (
            <div className="results">
                <StateView
                    emoji="♥"
                    title="Sevimlilar bo'sh"
                    message="Poster ustidagi ♥ tugmasi orqali filmlarni bu yerga qo'shing."
                    action={
                        <Link to="/" className="btn btn--ghost">
                            Barcha filmlar
                        </Link>
                    }
                />
            </div>
        )
    }

    return (
        <div className="results">
            <div className="results__head">
                <h1 className="results__title">Sevimlilar</h1>
                <div className="results__right">
                    <span className="results__count">{favorites.length} ta</span>
                </div>
            </div>
            <div className="pgrid">
                {favorites.map((f) => (
                    <PosterCard key={f.id} item={toCatalogItem(f)} />
                ))}
            </div>
        </div>
    )
}
