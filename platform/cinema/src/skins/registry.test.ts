import { describe, expect, it } from 'vitest'
import { LAYOUTS } from '../layouts'
import { LAYOUT_IDS, SKIN_IDS } from '../lib/appearance'
import { SKINS } from './registry'

describe('skin registry', () => {
    it('lists every skin id exactly once, in order', () => {
        expect(SKINS.map((s) => s.id)).toEqual([...SKIN_IDS])
    })
    it('only `native` has no stylesheet', () => {
        for (const s of SKINS) expect(s.load === null).toBe(s.id === 'native')
    })
    it('has labels and swatches for the picker', () => {
        for (const s of SKINS) {
            expect(s.label.uz.length).toBeGreaterThan(0)
            expect(s.label.ru.length).toBeGreaterThan(0)
            for (const c of Object.values(s.swatch)) expect(c).toMatch(/^#[0-9a-fA-F]{3,8}$/)
        }
    })
})

describe('layout registry', () => {
    it('lists every layout id exactly once, in order', () => {
        expect(LAYOUTS.map((l) => l.id)).toEqual([...LAYOUT_IDS])
    })
})
