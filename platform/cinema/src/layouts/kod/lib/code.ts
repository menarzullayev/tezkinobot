/**
 * The film code as a first-class presentation object (Concept B).
 *
 * The funnel is `Instagram reel → film code → bot → gate → watch`, so the code is what a
 * visitor arrives holding. On a kiosk board a code is a NUMBER: it has to be readable aloud,
 * typed on a phone keypad, and resolvable by `/code/:numericId`. So we surface a non-numeric
 * `custom_code` (e.g. the internal `live-zortv` bridge id) never as the code — it would not
 * survive the round trip through the command bar. Numeric vanity codes win, then `numeric_id`.
 *
 * Presentation only: no entitlement, no lookup, no network.
 */

/** The shape both `CatalogItem` and `CatalogDetail` satisfy for code resolution. */
export interface CodeBearing {
    numeric_id: number
    custom_code?: string | null
    /** ADR-024 #8 canonical DIRECT reel code — present on detail responses only. */
    direct_code?: string | null
}

const DIGITS = /^\d+$/

/** The numeric code a viewer sees and types. Falls back to `numeric_id`. */
export function filmCode(item: CodeBearing): number {
    const direct = item.direct_code?.trim()
    if (direct && DIGITS.test(direct)) return Number(direct)
    const custom = item.custom_code?.trim()
    if (custom && DIGITS.test(custom)) return Number(custom)
    return item.numeric_id
}

/**
 * Group a code into readable triples from the right — `91016` → `91 016`. A departure board
 * never runs six digits together; the grouping is what makes a code scannable at a glance.
 * Uses a narrow no-break space so the groups never wrap or get selected as separate words.
 */
export function groupCode(code: number | string): string {
    const raw = String(code)
    if (raw.length <= 4) return raw
    return raw.replace(/\B(?=(\d{3})+(?!\d))/g, ' ')
}

/** Route for a code — the URL itself carries the code, which is the whole concept. */
export function codeHref(item: CodeBearing & { id?: number }): string {
    const code = filmCode(item)
    if (Number.isFinite(code) && code > 0) return `/code/${code}`
    return item.id != null ? `/title/${item.id}` : '/'
}
