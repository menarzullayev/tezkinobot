/**
 * Per-film visual "tone" — a warm gradient used as the poster background when the
 * catalog item has no real `poster_url` yet (the handoff design does exactly this).
 * Deterministic per id so a title always renders the same tone across the app.
 */

// The eight tones from the Tezkino handoff (Tezkino.dc.html TONES).
export const TONES: string[] = [
    'radial-gradient(120% 85% at 28% 12%,rgba(217,119,87,.55),transparent 58%),linear-gradient(200deg,#4a2f24,#181210)',
    'radial-gradient(120% 85% at 70% 16%,rgba(120,132,96,.5),transparent 58%),linear-gradient(200deg,#33362a,#151711)',
    'radial-gradient(120% 85% at 30% 18%,rgba(201,100,66,.55),transparent 58%),linear-gradient(200deg,#2a2320,#120f0e)',
    'radial-gradient(120% 85% at 66% 14%,rgba(184,160,120,.5),transparent 58%),linear-gradient(200deg,#4a4033,#201b16)',
    'radial-gradient(120% 85% at 34% 14%,rgba(96,112,92,.55),transparent 55%),linear-gradient(200deg,#2c332a,#141712)',
    'radial-gradient(120% 85% at 68% 16%,rgba(217,119,87,.5),transparent 58%),linear-gradient(200deg,#52362a,#1a1310)',
    'radial-gradient(120% 85% at 30% 20%,rgba(158,128,96,.5),transparent 58%),linear-gradient(200deg,#3d3128,#171210)',
    'radial-gradient(120% 85% at 72% 14%,rgba(112,124,102,.5),transparent 55%),linear-gradient(200deg,#34362b,#15150f)',
]

/** Deterministic tone for a numeric seed (title id). */
export function toneForSeed(seed: number): string {
    const i = Math.abs(Math.trunc(seed)) % TONES.length
    return TONES[i]!
}

/**
 * A sensible quality badge for a title. The public catalog exposes only a coarse
 * `file_type`; when it already reads like a quality we surface it, otherwise we
 * fall back to a neutral "HD" so every poster carries the badge the design shows.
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
