/**
 * Per-title "tone" — the neutral plate shown where a real poster is missing, and
 * the idle backdrop behind the player.
 *
 * Concept A rule: a posterless card is NEUTRAL GREY plus the title, never a
 * coloured placeholder — invented colour reads as fake artwork and competes with
 * the real posters, which are the only light source on the page. So these plates
 * are achromatic: the variation is the direction of the lift, not the hue.
 *
 * Every value resolves through a design token; no colour literals live here.
 */

/** Six achromatic plates — same greys, different light direction. */
export const TONES: string[] = [
    'linear-gradient(160deg, var(--surface-2), var(--canvas))',
    'linear-gradient(200deg, var(--surface-2), var(--canvas))',
    'linear-gradient(120deg, var(--surface-2), var(--surface))',
    'radial-gradient(120% 90% at 30% 12%, var(--surface-2), var(--canvas) 70%)',
    'radial-gradient(120% 90% at 70% 16%, var(--surface-2), var(--canvas) 70%)',
    'linear-gradient(to bottom, var(--surface), var(--canvas))',
]

/** Deterministic tone for a numeric seed (title id) — a title always looks the same. */
export function toneForSeed(seed: number): string {
    const i = Math.abs(Math.trunc(seed)) % TONES.length
    return TONES[i]!
}

/**
 * A sensible quality badge for a title. The public catalog exposes only a coarse
 * `file_type`; when it already reads like a quality we surface it, otherwise we
 * fall back to a neutral "HD".
 */
/**
 * Haqiqiy sifat belgisi yoki `null`.
 *
 * `qualityBadge` noma'lum `file_type` uchun "HD" qaytaradi — katalogda esa u deyarli hamma yerda
 * `"video"`, ya'ni "HD" o'ylab topilgan. Bu yerda o'ylab topilmaydi: sifat noma'lum bo'lsa `null`
 * qaytadi va chaqiruvchi belgini umuman chizmaydi.
 */
export function qualityLabel(fileType: string | null | undefined): string | null {
    const raw = fileType?.trim()
    if (!raw) return null
    if (/^(4k|uhd)$/i.test(raw)) return '4K'
    if (/^\d{3,4}p$/i.test(raw)) return raw.toLowerCase()
    if (/^(hd|sd|fhd)$/i.test(raw)) return raw.toUpperCase()
    return null
}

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
