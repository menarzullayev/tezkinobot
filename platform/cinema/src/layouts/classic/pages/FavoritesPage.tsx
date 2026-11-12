import { Link } from 'react-router-dom'
import type { CatalogItem } from '../../../lib/api'
import { useFavorites, type FavItem } from '../../../lib/favorites'
import PosterCard from '../components/PosterCard'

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

    return (
        <div className="content" style={{ paddingTop: 24 }}>
            <div className="result-head">
                <h2>Sevimlilar</h2>
                {favorites.length > 0 && (
                    <div className="result-head__right">
                        <span className="result-head__count">{favorites.length} ta</span>
                    </div>
                )}
            </div>

            {favorites.length === 0 ? (
                <div className="empty-editorial">
                    <div className="empty-editorial__title">Sevimlilar bo‘sh</div>
                    <p>Poster ustidagi ♥ tugmasi orqali filmlarni bu yerga qo‘shing.</p>
                    <Link to="/" className="empty-editorial__btn">
                        Barcha filmlar
                    </Link>
                </div>
            ) : (
                <div className="poster-grid">
                    {favorites.map((f) => (
                        <PosterCard key={f.id} item={toCatalogItem(f)} />
                    ))}
                </div>
            )}
        </div>
    )
}
