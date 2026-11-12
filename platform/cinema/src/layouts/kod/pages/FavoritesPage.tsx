import { Link } from 'react-router-dom'
import type { CatalogItem } from '../../../lib/api'
import { useFavorites, type FavItem } from '../../../lib/favorites'
import TicketRow from '../components/TicketRow'
import { StateView } from '../components/StateViews'

/** Rebuild a CatalogItem good enough for a ticket row from the stored favourite snapshot. */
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

/** /favorites — the client-side "Sevimlilar" list, kept as saved stubs. */
export default function FavoritesPage() {
    const favorites = useFavorites()

    return (
        <div className="col">
            <section className="board">
                <div className="board__head">
                    <h1 className="board__title">Sevimlilar</h1>
                    {favorites.length > 0 && <span className="board__count">{favorites.length} ta</span>}
                </div>

                {favorites.length === 0 ? (
                    <StateView
                        title="Saqlangan bilet yo‘q"
                        message="Qatordagi ♥ tugmasi orqali filmlarni bu yerga qo‘shing."
                        action={
                            <Link to="/" className="btn btn--primary">
                                Katalogga o‘tish
                            </Link>
                        }
                    />
                ) : (
                    <div className="board__rows">
                        {favorites.map((f) => (
                            <TicketRow key={f.id} item={toCatalogItem(f)} />
                        ))}
                    </div>
                )}
            </section>
        </div>
    )
}
