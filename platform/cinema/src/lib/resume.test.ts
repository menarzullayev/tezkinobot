import { describe, expect, it } from 'vitest'
import { resumeSeekTarget } from './resume'

/**
 * Guards for the initial resume-on-load decision (WatchPlayer). The window is
 * MIN_POSITION (8s) < position < DONE_RATIO (0.95) * duration: don't resume trivial
 * opens, don't resume a near-finished title. When duration is unknown (0) only the
 * lower bound applies — better to resume than to lose the position.
 */
describe('resumeSeekTarget — initial resume window', () => {
    it('returns the position for a genuine mid-watch resume', () => {
        expect(resumeSeekTarget(600, 3600)).toBe(600)
    })

    it('skips trivial opens at or below MIN_POSITION (8s)', () => {
        expect(resumeSeekTarget(8, 3600)).toBeNull()
        expect(resumeSeekTarget(3, 3600)).toBeNull()
        expect(resumeSeekTarget(9, 3600)).toBe(9)
    })

    it('skips a near-finished position (>= 95% of a known duration)', () => {
        expect(resumeSeekTarget(3420, 3600)).toBeNull() // exactly 95%
        expect(resumeSeekTarget(3500, 3600)).toBeNull()
        expect(resumeSeekTarget(3419, 3600)).toBe(3419) // just under 95%
    })

    it('applies only the lower bound when duration is unknown (0)', () => {
        expect(resumeSeekTarget(600, 0)).toBe(600)
        expect(resumeSeekTarget(5, 0)).toBeNull()
    })

    it('returns null for missing / non-finite positions', () => {
        expect(resumeSeekTarget(undefined, 3600)).toBeNull()
        expect(resumeSeekTarget(NaN, 3600)).toBeNull()
    })
})
