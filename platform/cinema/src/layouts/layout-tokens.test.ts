import { describe, expect, it } from 'vitest'
// @ts-ignore -- the cinema project has no @types/node
import { readFileSync } from 'node:fs'

/**
 * Skin adapter contract (docs/design/2026-11-13-appearance-system.md §1.2): a layout's token block must read every
 * skin token with the layout's native value as the fallback, otherwise a skin change is invisible (or, worse, the
 * `native` skin stops looking like the layout). Guard the two packages that were ported from existing designs.
 */
// Vitest stubs `.css` imports (even `?raw`) to an empty string, so the files are read from disk.
const sheets: Record<string, string> = {
    './classic/styles.css': readFileSync(new URL('./classic/styles.css', import.meta.url), 'utf8'),
    './afisha/styles.css': readFileSync(new URL('./afisha/styles.css', import.meta.url), 'utf8'),
}

const REQUIRED_TOKENS = [
    '--sk-bg',
    '--sk-surface',
    '--sk-surface-2',
    '--sk-ink',
    '--sk-text-2',
    '--sk-text-3',
    '--sk-line',
    '--sk-line-strong',
    '--sk-accent',
    '--sk-accent-ink',
    '--sk-accent-wash',
    '--sk-live',
    '--sk-scrim',
    '--sk-radius-sm',
    '--sk-radius',
    '--sk-radius-lg',
    '--sk-border-w',
    '--sk-shadow-1',
    '--sk-shadow-2',
    '--sk-shadow-inset',
    '--sk-blur',
    '--sk-card-bg',
    '--sk-backdrop',
    '--sk-font-display',
    '--sk-font-body',
    '--sk-font-mono',
    '--sk-display-weight',
    '--sk-display-tracking',
    '--sk-label-case',
]

describe('layout token adapters', () => {
    const entries = Object.entries(sheets)

    it('negative: the checks would flag a rule that reads a skin token without a fallback', () => {
        const bad = '.card { color: var(--sk-ink); }'
        expect(bad).not.toContain('var(--sk-ink,')
        expect(/var\(--sk-[a-z0-9-]+\)/.test(bad)).toBe(true)
        expect(bad).not.toMatch(/^\s*--(r-[a-z]+|[a-z0-9-]+-skin)\s*:/)
    })

    it('finds both layout stylesheets', () => {
        expect(entries.map(([p]) => p).sort()).toEqual(['./afisha/styles.css', './classic/styles.css'])
    })

    for (const [path, css] of entries) {
        describe(path, () => {
            for (const token of REQUIRED_TOKENS) {
                it(`reads ${token} with a native fallback`, () => {
                    expect(css).toContain(`var(${token},`)
                })
            }

            it('uses a bare var(--sk-*) only in the derived helpers that are meant to stay unset without a skin', () => {
                // `--r-md: var(--sk-radius)` / `--x-skin: color-mix(… var(--sk-accent) …)` are invalid (= unset) without a
                // skin, which is exactly what lets `var(--r-md, 14px)` fall back to the native pixels.
                const bare = css.split(/\r?\n/).filter((line) => /var\(--sk-[a-z0-9-]+\)/.test(line))
                for (const line of bare) {
                    expect(line).toMatch(/^\s*--(r-[a-z]+|[a-z0-9-]+-skin)\s*:/)
                }
            })

            it('never declares a skin token itself (skins own --sk-*)', () => {
                expect(css).not.toMatch(/^\s*--sk-[a-z0-9-]+\s*:/m)
            })
        })
    }
})
