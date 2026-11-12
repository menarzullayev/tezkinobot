/**
 * Neutral fill for a title that has no poster.
 *
 * Concept C is achromatic: the chrome carries no hue at all, so a posterless
 * card gets a neutral graphite wash plus its title — never a coloured
 * placeholder. The wash is built entirely from design tokens (no literal
 * colours here) and only its angle varies with the id, so a title always looks
 * the same wherever it appears without introducing a palette.
 */

/** Deterministic angle (deg) so one title always renders the same wash. */
function angleForSeed(seed: number): number {
    const i = Math.abs(Math.trunc(seed)) % 6
    return 140 + i * 12
}

/** Token-only neutral gradient used as the poster fallback background. */
export function toneForSeed(seed: number): string {
    return `linear-gradient(${angleForSeed(seed)}deg, var(--surface-2), var(--surface))`
}

/**
 * A quality label for a media file. The public catalog exposes only a coarse
 * `file_type`; when it already reads like a quality we surface it, otherwise we
 * return null so the caller omits the label rather than inventing one. (Almost
 * every row carries the container `video`, which says nothing about quality —
 * printing a blanket "HD" there would be fabricated data.)
 */
export function qualityBadge(fileType: string | null | undefined): string | null {
    const raw = fileType?.trim()
    if (!raw) return null
    if (/^(4k|uhd)$/i.test(raw)) return '4K'
    if (/^\d{3,4}p$/i.test(raw)) return raw.toLowerCase()
    if (/^(hd|sd|fhd)$/i.test(raw)) return raw.toUpperCase()
    return null
}

/**
 * Display label for one entry in the player's quality selector.
 *
 * Some titles expose internal variant keys ("src1", "src2") instead of real
 * quality names. Those are genuine, selectable alternate streams, so the option
 * stays — but it is labelled as the source it actually is rather than shown as
 * a quality it is not.
 */
export function qualityLabel(value: string, index: number): string {
    return qualityBadge(value) ?? `Manba ${index + 1}`
}
