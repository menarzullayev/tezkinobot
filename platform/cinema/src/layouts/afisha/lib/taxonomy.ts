/**
 * Browse taxonomy for the filter sheet: content types, a year range, and genres.
 *
 * Concept A dropped the genre icon grid. The home page is posters; filtering is a
 * utility that lives in a sheet, and there a 17-item icon wall is noise — a decorative
 * glyph per genre adds no information the label doesn't already carry. So genres are
 * plain labels now (the SVG paths are gone with the grid that used them).
 *
 * A genre's Uzbek label doubles as the `genre` browse param sent to the catalog. If the
 * backend stores a different genre string, that filter simply returns an empty state —
 * honest wiring, not fabricated data.
 */
import type { CatalogContentType } from '../../../lib/api'

export const CONTENT_TYPES: Array<{ type: CatalogContentType; label: string }> = [
    { type: 'movie', label: 'Kinolar' },
    { type: 'series', label: 'Seriallar' },
    { type: 'cartoon', label: 'Multfilmlar' },
]

/** Year chips — newest first. */
export const YEARS: number[] = [2026, 2025, 2024, 2023, 2022, 2021, 2020, 2019]

/** Genre labels — also the value sent as the `genre` browse param. */
export const GENRES: string[] = [
    'Jangari',
    'Komediya',
    'Triller',
    'Drama',
    'Oilaviy',
    'Multfilm',
    'Fantastika',
    'Ilmiy-fantastika',
    "Qo'rqinchli",
    'Melodrama',
    'Detektiv',
    'Tarixiy',
    'Sarguzasht',
    'Hujjatli',
    'Sport',
    'Musiqiy',
    'Fentezi',
]
