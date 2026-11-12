import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
    APPEARANCE_KEY,
    DEFAULT_APPEARANCE,
    LAYOUT_IDS,
    SKIN_IDS,
    __resetAppearanceForTests,
    getAppearance,
    parseAppearance,
    setAppearance,
} from './appearance'

describe('parseAppearance', () => {
    it('accepts every known layout and skin', () => {
        for (const layout of LAYOUT_IDS) for (const skin of SKIN_IDS) expect(parseAppearance({ layout, skin })).toEqual({ layout, skin })
    })
    it('falls back per field for unknown values', () => {
        expect(parseAppearance({ layout: 'nope', skin: 'swiss' })).toEqual({ layout: DEFAULT_APPEARANCE.layout, skin: 'swiss' })
        expect(parseAppearance({ layout: 'kod', skin: '<script>' })).toEqual({ layout: 'kod', skin: DEFAULT_APPEARANCE.skin })
    })
    it('survives corrupt input', () => {
        for (const bad of ['{', 'null', '[]', '42', undefined, null, 7]) expect(parseAppearance(bad)).toEqual(DEFAULT_APPEARANCE)
    })
})

describe('store', () => {
    // The suite runs in plain node: stub the two browser globals the store touches.
    let storage: Map<string, string>
    let dataset: Record<string, string>
    beforeEach(() => {
        storage = new Map()
        dataset = {}
        vi.stubGlobal('localStorage', {
            getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
            setItem: (k: string, v: string) => void storage.set(k, v),
        })
        vi.stubGlobal('document', { documentElement: { dataset } })
        __resetAppearanceForTests()
    })
    it('persists and reflects on <html>', () => {
        setAppearance({ layout: 'arxiv', skin: 'terminal' })
        expect(getAppearance()).toEqual({ layout: 'arxiv', skin: 'terminal' })
        expect(dataset.layout).toBe('arxiv')
        expect(dataset.skin).toBe('terminal')
        expect(JSON.parse(storage.get(APPEARANCE_KEY)!)).toEqual({ layout: 'arxiv', skin: 'terminal' })
    })
    it('ignores invalid patches instead of storing them', () => {
        setAppearance({ layout: 'kod' })
        setAppearance({ skin: 'definitely-not-a-skin' as never })
        expect(getAppearance()).toEqual({ layout: 'kod', skin: DEFAULT_APPEARANCE.skin })
    })
    it('reads a corrupt stored value as the defaults', () => {
        storage.set(APPEARANCE_KEY, '{"layout":')
        __resetAppearanceForTests()
        expect(getAppearance()).toEqual(DEFAULT_APPEARANCE)
    })
})
