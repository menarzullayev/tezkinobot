import { describe, expect, it } from 'vitest'
import { cleanDurationText, cleanEpisodeBadge, formatClock } from './format'

/**
 * Guards for the resume-banner clock. Seconds are always two digits; minutes stay
 * unpadded under an hour (player convention: "8:32", not "08:32"), padded past it.
 */
describe('formatClock — MM:SS / H:MM:SS', () => {
    it('formats sub-minute positions with padded seconds', () => {
        expect(formatClock(9)).toBe('0:09')
        expect(formatClock(45)).toBe('0:45')
    })

    it('formats minutes:seconds under an hour without padding the minutes', () => {
        expect(formatClock(90)).toBe('1:30')
        expect(formatClock(512)).toBe('8:32')
        expect(formatClock(3599)).toBe('59:59')
    })

    it('switches to H:MM:SS past an hour and pads the minutes', () => {
        expect(formatClock(3600)).toBe('1:00:00')
        expect(formatClock(3661)).toBe('1:01:01')
        expect(formatClock(7325)).toBe('2:02:05')
    })

    it('floors fractional seconds', () => {
        expect(formatClock(92.9)).toBe('1:32')
    })

    it('clamps non-finite / negative input to 0:00', () => {
        expect(formatClock(0)).toBe('0:00')
        expect(formatClock(-5)).toBe('0:00')
        expect(formatClock(NaN)).toBe('0:00')
        expect(formatClock(Infinity)).toBe('0:00')
    })
})

describe('cleanDurationText', () => {
    it('strips meta bleed after minutes', () => {
        expect(
            cleanDurationText('87 min Aktyorlar Rejissyor Рада Митчелл'),
        ).toBe('87 min')
    })

    it('keeps hour + minute forms', () => {
        expect(cleanDurationText('1 soat 45 min')).toBe('1 soat 45 min')
    })

    it('returns null for empty / non-numeric junk', () => {
        expect(cleanDurationText('')).toBeNull()
        expect(cleanDurationText('Aktyorlar')).toBeNull()
    })
})

describe('cleanEpisodeBadge', () => {
    it('strips xfgiven tags', () => {
        expect(cleanEpisodeBadge('[xfgiven_foo]Premyera[/xfgiven_foo]')).toBe('Premyera')
    })
})
