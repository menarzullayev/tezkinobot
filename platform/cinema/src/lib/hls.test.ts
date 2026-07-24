import { describe, expect, it } from 'vitest'
import { isBlockedFootballUrl, isHlsUrl } from './hls'

describe('isHlsUrl', () => {
    it('detects m3u8 paths', () => {
        expect(isHlsUrl('https://stream8.cinerama.uz/1016/tracks-v1a1/mono.m3u8')).toBe(true)
        expect(isHlsUrl('/v1/play?sig=abc')).toBe(false)
        expect(isHlsUrl('https://cdn.example/x.mp4')).toBe(false)
        expect(isHlsUrl(null)).toBe(false)
    })
})

describe('isBlockedFootballUrl', () => {
    it('detects cinerama football slate redirects', () => {
        expect(isBlockedFootballUrl('https://cache8.cinerama.uz/blocked-football/index.m3u8')).toBe(true)
        expect(isBlockedFootballUrl('https://stream8.cinerama.uz/1016/tracks-v1a1/mono.m3u8')).toBe(false)
    })
})
