import { describe, expect, it } from 'vitest'
import {
    fallbackQualityChain,
    formatQualityLabel,
    isQualityLabel,
    playableQualities,
    qualityBase,
    resolveQuality,
    sortQualitiesDesc,
} from './quality'

describe('resolveQuality', () => {
    it('keeps auto', () => {
        expect(resolveQuality('auto', ['720p', '480p'])).toBe('auto')
        expect(resolveQuality('', ['720p'])).toBe('auto')
    })

    it('keeps a preferred label when the title offers it', () => {
        expect(resolveQuality('720p', ['1080p', '720p', '480p'])).toBe('720p')
    })

    it('falls back to auto when the sticky choice is missing', () => {
        expect(resolveQuality('src2', ['720p', '480p'])).toBe('auto')
        expect(resolveQuality('1080p', [])).toBe('auto')
        expect(resolveQuality('1080p', null)).toBe('auto')
    })

    it('ignores crawl junk labels like src1', () => {
        expect(resolveQuality('src1', ['src1'])).toBe('auto')
        expect(resolveQuality('auto', ['src1', '720p'])).toBe('auto')
    })
})

describe('playableQualities / isQualityLabel', () => {
    it('keeps only Np / Np-server tokens', () => {
        expect(isQualityLabel('720p')).toBe(true)
        expect(isQualityLabel('480p-2')).toBe(true)
        expect(isQualityLabel('src1')).toBe(false)
        expect(playableQualities(['src1', '720p', '480p-2', 'auto'])).toEqual(['720p', '480p-2'])
        expect(playableQualities(['src1'])).toEqual([])
    })
})

describe('qualityBase / formatQualityLabel', () => {
    it('strips server suffix', () => {
        expect(qualityBase('480p-2')).toBe('480p')
        expect(qualityBase('1080p-2-3')).toBe('1080p')
        expect(qualityBase('720p')).toBe('720p')
    })

    it('labels same-resolution peers as N-server', () => {
        const opts = ['1080p', '1080p-2', '1080p-3', '720p', '480p-2']
        expect(formatQualityLabel('auto', opts)).toBe('Auto')
        expect(formatQualityLabel('720p', opts)).toBe('720p')
        expect(formatQualityLabel('1080p', opts)).toBe('1080p · 1-server')
        expect(formatQualityLabel('1080p-2', opts)).toBe('1080p · 2-server')
        expect(formatQualityLabel('1080p-3', opts)).toBe('1080p · 3-server')
        expect(formatQualityLabel('480p-2', opts)).toBe('480p')
    })
})

describe('fallbackQualityChain', () => {
    it('tries same resolution first, then others highest-first', () => {
        const opts = ['1080p', '1080p-2', '720p', '480p']
        expect(fallbackQualityChain('1080p', opts)).toEqual(['1080p-2', '720p', '480p'])
        expect(fallbackQualityChain('auto', opts)[0]).toBe('1080p')
    })

    it('sorts highest first', () => {
        expect(sortQualitiesDesc(['480p', '1080p-2', '720p'])).toEqual(['1080p-2', '720p', '480p'])
    })
})
