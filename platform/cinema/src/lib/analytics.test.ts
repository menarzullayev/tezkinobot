/**
 * ADR-021 client half — the two properties that matter before this ships.
 *
 * 1. INERT without configuration: no key ⇒ no network, no globals. This is what makes it safe to land the
 *    instrumentation before the PO has picked a provider or created an account.
 * 2. The privacy boundary holds: a raw telegram_id must never appear in a payload.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

describe('external analytics — unconfigured build', () => {
    const fetchSpy = vi.fn()

    beforeEach(() => {
        vi.resetModules()
        vi.stubGlobal('fetch', fetchSpy)
        fetchSpy.mockReset()
    })

    afterEach(() => {
        vi.unstubAllGlobals()
    })

    it('sends nothing when VITE_ANALYTICS_KEY is absent (the default build)', async () => {
        const mod = await import('./analytics')
        expect(mod.analyticsEnabled).toBe(false)

        mod.track(mod.EV.playClicked, { id: 'am-1' })
        await mod.identify(1808327630)
        mod.track(mod.EV.gateShown, { reason: 'login' })

        expect(fetchSpy).not.toHaveBeenCalled()
    })

    it('identify() on an unconfigured build cannot leak an id', async () => {
        const mod = await import('./analytics')
        await mod.identify(1808327630)
        mod.track(mod.EV.titleViewed, { id: 'am-1' })
        expect(fetchSpy).not.toHaveBeenCalled()
    })
})

describe('external analytics — configured build', () => {
    const fetchSpy = vi.fn(() => Promise.resolve({ ok: true } as Response))

    beforeEach(() => {
        vi.resetModules()
        vi.stubEnv('VITE_ANALYTICS_KEY', 'test-key')
        vi.stubEnv('VITE_ANALYTICS_HOST', 'https://analytics.example/')
        vi.stubGlobal('fetch', fetchSpy)
        fetchSpy.mockClear()
    })

    afterEach(() => {
        vi.unstubAllEnvs()
        vi.unstubAllGlobals()
    })

    it('posts an event with the surface tag and no raw id', async () => {
        const mod = await import('./analytics')
        expect(mod.analyticsEnabled).toBe(true)

        mod.track(mod.EV.playClicked, { id: 'am-18390' })

        expect(fetchSpy).toHaveBeenCalledTimes(1)
        const [url, init] = fetchSpy.mock.calls[0] as unknown as [string, RequestInit]
        expect(url).toBe('https://analytics.example/e') // trailing slash normalised
        expect(init.keepalive).toBe(true)

        const body = JSON.parse(init.body as string)
        expect(body.n).toBe('play.clicked')
        expect(body.p).toEqual({ id: 'am-18390' })
        expect(body.s).toBe('web') // no window.Telegram in jsdom/node
        expect(body.id).toBeNull() // identify() has not run
    })

    it('NEVER puts the raw telegram_id in the payload after identify()', async () => {
        const mod = await import('./analytics')
        const rawId = 1808327630

        await mod.identify(rawId)
        mod.track(mod.EV.titleViewed, { id: 'am-1' })

        const [, init] = fetchSpy.mock.calls[0] as unknown as [string, RequestInit]
        const raw = init.body as string
        expect(raw).not.toContain(String(rawId))

        const body = JSON.parse(raw)
        if (body.id !== null) {
            // When SubtleCrypto is available the id is a salted SHA-256 hex digest, not the id itself.
            expect(body.id).toMatch(/^[0-9a-f]{64}$/)
            expect(body.id).not.toBe(String(rawId))
        }
    })

    it('a transport failure never throws into the caller', async () => {
        fetchSpy.mockImplementationOnce(() => Promise.reject(new Error('network down')))
        const mod = await import('./analytics')
        expect(() => mod.track(mod.EV.gateShown, { reason: 'login' })).not.toThrow()
    })
})
