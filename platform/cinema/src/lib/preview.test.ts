import { describe, expect, it } from 'vitest'

/** Mirrors WatchPlayer's gate→preview eligibility (§18.5 b). */
function shouldOfferPreview(status: number, requiredAction: string | null, alreadyPreviewing: boolean): boolean {
    if (alreadyPreviewing) return false
    if (status !== 403) return false
    return (
        requiredAction === 'login' ||
        requiredAction === 'join_channel' ||
        requiredAction === 'premium_required' ||
        requiredAction === 'purchase_required'
    )
}

describe('§18.5 preview eligibility', () => {
    it('offers preview on join_channel / login 403', () => {
        expect(shouldOfferPreview(403, 'join_channel', false)).toBe(true)
        expect(shouldOfferPreview(403, 'login', false)).toBe(true)
    })

    it('skips when already in preview or non-gate errors', () => {
        expect(shouldOfferPreview(403, 'join_channel', true)).toBe(false)
        expect(shouldOfferPreview(404, null, false)).toBe(false)
        expect(shouldOfferPreview(429, null, false)).toBe(false)
    })
})
