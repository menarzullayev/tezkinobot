import { describe, expect, it } from 'vitest'
import { scopeSelector } from './vite.layout-scope'

const S = 'html[data-layout="kod"]'

describe('scopeSelector', () => {
    it('turns :root and html into the scope itself', () => {
        expect(scopeSelector(':root', S)).toBe(S)
        expect(scopeSelector('html', S)).toBe(S)
    })
    it('merges html-level attribute selectors into the scope', () => {
        expect(scopeSelector("[data-theme='dark']", S)).toBe(`${S}[data-theme='dark']`)
        expect(scopeSelector(':root[data-theme="light"]', S)).toBe(`${S}[data-theme="light"]`)
        expect(scopeSelector('[data-skin="glass"]', S)).toBe(`${S}[data-skin="glass"]`)
    })
    it('keeps body and ordinary selectors as descendants', () => {
        expect(scopeSelector('body', S)).toBe(`${S} body`)
        expect(scopeSelector('.card:hover > a', S)).toBe(`${S} .card:hover > a`)
        expect(scopeSelector('#root', S)).toBe(`${S} #root`)
    })
})
