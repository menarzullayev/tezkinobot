import { describe, expect, it } from 'vitest'
import { seenIds, topGenre } from './recommendations'

/**
 * Regression guards for the For-You rail's genre-affinity logic (ADR-015). The free-text genre normalization is
 * the fragile part: the `\bva\b` word-boundary split must NOT break "Avangard"/"Nirvana", the hyphen in
 * "Ilmiy-fantastika" must survive, and empty/null input must yield `null` (never `''`, which would query the
 * catalog with an empty genre and match everything).
 */
describe('topGenre — free-text genre normalization + ranking', () => {
    it('splits multi-genre on comma, slash, and Uzbek/English "va"/"and"', () => {
        // Single tied multi-genre string yields two counted tokens — the frequency winner across MORE items
        // is what matters; these assertions pin the split + the majority pick.
        expect(topGenre([{ id: 1, genre: 'Komediya/Melodrama' }, { id: 2, genre: 'Komediya' }])).toBe('komediya')
        expect(topGenre([{ id: 1, genre: 'Drama va Komediya' }, { id: 2, genre: 'Drama' }])).toBe('drama')
        expect(topGenre([{ id: 1, genre: 'Jangari and Drama' }, { id: 2, genre: 'Jangari' }])).toBe('jangari')
    })

    it('does NOT split words that merely contain "va"/"and" (word-boundary safety)', () => {
        // "Avangard" must stay one token, not become "a" + "ngard".
        expect(topGenre([{ id: 1, genre: 'Avangard' }])).toBe('avangard')
    })

    it('preserves hyphens (real taxonomy value "Ilmiy-fantastika")', () => {
        expect(topGenre([{ id: 1, genre: 'Ilmiy-fantastika' }])).toBe('ilmiy-fantastika')
    })

    it('is case-insensitive (lowercases so the backend ilike matcher hits)', () => {
        expect(topGenre([{ id: 1, genre: 'DRAMA' }])).toBe('drama')
    })

    it('picks the most frequent genre', () => {
        const items = [
            { id: 1, genre: 'Drama' },
            { id: 2, genre: 'Drama, Komediya' },
            { id: 3, genre: 'Triller' },
        ]
        expect(topGenre(items)).toBe('drama')
    })

    it('returns null on no signal (empty / all-null / whitespace) — never an empty token', () => {
        expect(topGenre([])).toBeNull()
        expect(topGenre([{ id: 1, genre: null }])).toBeNull()
        expect(topGenre([{ id: 1, genre: '   ' }])).toBeNull()
        expect(topGenre([{ id: 1, genre: ',' }])).toBeNull()
    })

    it('breaks ties toward the most recently seen genre (arrays are newest-first)', () => {
        expect(topGenre([{ id: 1, genre: 'Jangari' }, { id: 2, genre: 'Drama' }])).toBe('jangari')
    })
})

describe('seenIds — union + dedup of watched/favorited ids', () => {
    it('unions both lists and dedups', () => {
        const seen = seenIds(
            [{ id: 1, genre: 'x' }, { id: 2, genre: 'y' }],
            [{ id: 2, genre: 'y' }, { id: 3, genre: 'z' }],
        )
        expect([...seen].sort()).toEqual([1, 2, 3])
    })

    it('is empty for no history', () => {
        expect(seenIds([], []).size).toBe(0)
    })
})
