/**
 * "Siz uchun" (For You) — V1 client-side recommendation signal (ADR-015).
 *
 * Derives the viewer's top genre from their local resume + favorite history, plus the set of titles they've
 * already engaged with (to exclude from the rail). Purely client-side, credential-free, and degrades to nothing
 * for anonymous / cold-start users — the rail self-hides when there's no signal (no blank shelf, no popularity
 * "lie" under a personalized title). Collaborative filtering / interaction-event logs are explicitly out of
 * scope (would break the core metadata gate — see ADR-015).
 *
 * The genre field is free-text (LLM classification), NOT an enum: a title may carry "Drama, Triller" or vary in
 * casing/separators. So we normalize (lowercase, split on common separators) before counting, and feed a single
 * clean genre token back to the browse query — otherwise `genre=Drama, Triller` matches almost nothing server-side.
 */

/** Minimal shape both resume and favorite items satisfy (id + free-text genre). */
export interface GenreSignalItem {
    id: number
    genre: string | null
}

// Split a free-text genre string into normalized tokens. Handles multi-genre ("Drama, Triller" / "Drama/Fantastika"
// / "Drama va Komediya") and trims/casefolds so counting is stable.
function genreTokens(raw: string | null): string[] {
    if (!raw) return []
    return raw
        .split(/[,/|;·]|\bva\b|\band\b/i)
        .map((t) => t.trim().toLowerCase())
        .filter((t) => t.length > 0)
}

/**
 * The viewer's single most-frequent genre across their resume + favorites, or null when there's no signal.
 * Ties break toward the genre seen most recently (arrays are newest-first), which the insertion order preserves.
 */
export function topGenre(items: GenreSignalItem[]): string | null {
    const counts = new Map<string, number>()
    // Iterate oldest→newest so that on a tie the more recently seen genre ends up "last written" and wins below.
    for (let i = items.length - 1; i >= 0; i--) {
        for (const tok of genreTokens(items[i]!.genre)) {
            counts.set(tok, (counts.get(tok) ?? 0) + 1)
        }
    }
    let best: string | null = null
    let bestCount = 0
    for (const [genre, count] of counts) {
        if (count >= bestCount) {
            best = genre
            bestCount = count
        }
    }
    return best
}

/** The set of title ids the viewer has already watched or favorited — excluded from the For-You rail. */
export function seenIds(...lists: GenreSignalItem[][]): Set<number> {
    const seen = new Set<number>()
    for (const list of lists) for (const it of list) seen.add(it.id)
    return seen
}
