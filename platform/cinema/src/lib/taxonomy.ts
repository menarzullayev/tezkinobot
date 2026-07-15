/**
 * Browse taxonomy shown in the shell: content types, a year range, and the genre
 * grid. Genres carry the handoff's line-icon path and their Uzbek label doubles as
 * the `genre` browse param sent to useCatalogBrowseInfinite. (If the backend stores a
 * different genre string, that filter simply returns an empty state — honest wiring,
 * not fabricated data.)
 */
import type { CatalogContentType } from './api'

export interface GenreDef {
    /** Uzbek label — also the value sent as the `genre` browse param. */
    label: string
    /** SVG path `d` for the genre's line icon. */
    d: string
}

export const CONTENT_TYPES: Array<{ type: CatalogContentType; label: string }> = [
    { type: 'movie', label: 'Kinolar' },
    { type: 'series', label: 'Seriallar' },
    { type: 'cartoon', label: 'Multfilmlar' },
]

/** Year chips — newest first, matching the handoff's range. */
export const YEARS: number[] = [2026, 2025, 2024, 2023, 2022, 2021, 2020, 2019]

// Genre labels + icons lifted from the handoff's genre grid (Tezkino.dc.html GENRES).
export const GENRES: GenreDef[] = [
    { label: 'Jangari', d: 'M14.5 3.5 20 9l-2 2-5.5-5.5zM12.5 7 3 16.5V21h4.5L17 11.5' },
    { label: 'Komediya', d: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M8.5 14s1.3 2 3.5 2 3.5-2 3.5-2M9 9.5h.01M15 9.5h.01' },
    { label: 'Triller', d: 'M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12M12 9.2a2.8 2.8 0 1 0 0 5.6 2.8 2.8 0 0 0 0-5.6' },
    { label: 'Drama', d: 'M4 5h7v5.5A3.5 3.5 0 0 1 4 10.5zM13 8h7v5.5a3.5 3.5 0 0 1-7 0z' },
    { label: 'Oilaviy', d: 'M9 6a3 3 0 1 0 0 6 3 3 0 0 0 0-6M3.5 20a5.5 5.5 0 0 1 11 0M16 7a3 3 0 0 1 0 6M20.5 20a5.5 5.5 0 0 0-3.5-5.1' },
    { label: 'Multfilm', d: 'M12 3.5l2.4 5.9 6.1.5-4.6 4 1.4 6-5.3-3.2L6.7 20l1.4-6-4.6-4 6.1-.5z' },
    { label: 'Fantastika', d: 'M12 3l1.8 4.7L18.5 9l-4.7 1.3L12 15l-1.8-4.7L5.5 9l4.7-1.3zM6 15l.7 1.8 1.8.7-1.8.7L6 21l-.7-1.8L3.5 18.5l1.8-.7z' },
    { label: 'Ilmiy-fantastika', d: 'M12 3c3 1.5 4.5 4.5 4.5 8L15 15H9l-1.5-4c0-3.5 1.5-6.5 4.5-8zM12 8.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3M9.5 18l1-2M14.5 18l-1-2' },
    { label: "Qo'rqinchli", d: 'M6 20v-9a6 6 0 0 1 12 0v9l-2-1.5L14 20l-2-1.5L10 20l-2-1.5zM9.5 11h.01M14.5 11h.01' },
    { label: 'Melodrama', d: 'M12 21s-7-4.5-9.5-9C1 9 2.5 5.3 6 5.3c2 0 3.2 1.3 4 2.4.8-1.1 2-2.4 4-2.4 3.5 0 5 3.7 3.5 6.7C19 16.5 12 21 12 21z' },
    { label: 'Detektiv', d: 'M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13M15.5 15.5 20 20' },
    { label: 'Tarixiy', d: 'M4 9l8-4.5L20 9v1H4zM6 11v6M10 11v6M14 11v6M18 11v6M3.5 20h17' },
    { label: 'Sarguzasht', d: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M14.5 9.5l-1.7 5-5 1.7 1.7-5z' },
    { label: 'Hujjatli', d: 'M3 8a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM16 10l5-3v10l-5-3z' },
    { label: 'Sport', d: 'M7 4h10v3a5 5 0 0 1-10 0zM7 5H4.5v1.5a2.5 2.5 0 0 0 2.5 2.5M17 5h2.5v1.5a2.5 2.5 0 0 1-2.5 2.5M10 13h4v3h-4zM8.5 20h7l-.5-4h-6z' },
    { label: 'Musiqiy', d: 'M9 18a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5M9 15.5V5l9-2v9.5M18 12.5a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0' },
    { label: 'Fentezi', d: 'M12 3 6.5 15h11zM4.5 18h15v2h-15zM12 6.5l.6 1.6M15 10.5l1.4.5' },
]
