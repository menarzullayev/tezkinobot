/**
 * Presentation helpers for catalog media.
 *
 * Concept B has NO per-title gradient tone. A poster-less title renders a neutral surface plate
 * carrying its own code — never a generated colour. Colour on this canvas means exactly one
 * thing (signal amber = the code), so inventing a hue per film would put a second accent on
 * every row. The old `TONES` / `toneForSeed` gradients are deliberately gone.
 */

/**
 * A sensible quality badge for a title. The public catalog exposes only a coarse
 * `file_type`; when it already reads like a quality we surface it, otherwise we
 * fall back to a neutral "HD".
 */
export function qualityBadge(fileType: string | null | undefined): string {
    if (!fileType) return 'HD'
    const raw = fileType.trim()
    if (!raw) return 'HD'
    // Already a quality-like token (1080p, 720p, 4k, hd, uhd) → normalize casing.
    if (/^(4k|uhd)$/i.test(raw)) return '4K'
    if (/^\d{3,4}p$/i.test(raw)) return raw.toLowerCase()
    if (/^(hd|sd|fhd)$/i.test(raw)) return raw.toUpperCase()
    // A container / mime (mp4, mkv, video…) tells us nothing about quality → default.
    return 'HD'
}
