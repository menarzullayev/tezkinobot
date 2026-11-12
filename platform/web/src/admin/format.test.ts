import { describe, expect, it } from 'vitest'
import { formatDateTime } from './format'

describe('formatDateTime', () => {
    it('returns em-dash for empty', () => {
        expect(formatDateTime(null)).toBe('—')
        expect(formatDateTime(undefined)).toBe('—')
        expect(formatDateTime('')).toBe('—')
    })

    it('returns original string when unparseable', () => {
        expect(formatDateTime('not-a-date')).toBe('not-a-date')
    })

    it('formats a valid ISO timestamp', () => {
        const out = formatDateTime('2026-08-02T12:00:00.000Z')
        expect(out).not.toBe('—')
        expect(out).toMatch(/2026/)
    })
})
