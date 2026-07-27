/**
 * Mini App version gating.
 *
 * telegram-web-app.js defines every method regardless of the client's version and warns internally
 * when it is too low, so optional chaining never prevented the call — the version has to be compared
 * first. The comparison is the part worth pinning: "6.10" must beat "6.9", which a string or float
 * compare both get wrong.
 */
import { describe, expect, it } from 'vitest'
import { versionAtLeast } from './telegram'

describe('versionAtLeast', () => {
    it('accepts an equal or newer version', () => {
        expect(versionAtLeast('6.1', '6.1')).toBe(true)
        expect(versionAtLeast('6.2', '6.1')).toBe(true)
        expect(versionAtLeast('7.0', '6.1')).toBe(true)
        expect(versionAtLeast('8.0', '8.0')).toBe(true)
    })

    it('rejects an older version — the case that produced the warnings', () => {
        // The reported client: WebApp 6.0, while header colour / haptics / BackButton need 6.1.
        expect(versionAtLeast('6.0', '6.1')).toBe(false)
        expect(versionAtLeast('6.0', '8.0')).toBe(false)
        expect(versionAtLeast('5.9', '6.0')).toBe(false)
    })

    it('compares numerically, not lexically', () => {
        // "6.10" > "6.9" as versions, but "6.10" < "6.9" as strings and 6.10 < 6.9 as floats.
        expect(versionAtLeast('6.10', '6.9')).toBe(true)
        expect(versionAtLeast('6.9', '6.10')).toBe(false)
        expect(versionAtLeast('7.10', '7.2')).toBe(true)
    })

    it('pads missing components with zero', () => {
        expect(versionAtLeast('7', '7.0')).toBe(true)
        expect(versionAtLeast('7', '7.1')).toBe(false)
        expect(versionAtLeast('7.1', '7')).toBe(true)
    })

    it('fails closed on a missing or unparseable version', () => {
        // Unknown version → assume unsupported, so we stay silent rather than risk the warning.
        expect(versionAtLeast(undefined, '6.1')).toBe(false)
        expect(versionAtLeast('', '6.1')).toBe(false)
        expect(versionAtLeast('abc', '6.1')).toBe(false)
    })
})
