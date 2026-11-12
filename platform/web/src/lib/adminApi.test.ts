import { afterEach, describe, expect, it, vi } from 'vitest'
import {
    ADMIN_TOKEN_KEY,
    adminErrorMessage,
    clearAdminToken,
    getAdminToken,
    isAuthError,
    probeAdminToken,
    setAdminAuthErrorHandler,
    setAdminToken,
    adminApi,
} from './adminApi'

describe('admin token helpers', () => {
    it('round-trips sessionStorage', () => {
        expect(getAdminToken()).toBeNull()
        setAdminToken('secret')
        expect(getAdminToken()).toBe('secret')
        expect(sessionStorage.getItem(ADMIN_TOKEN_KEY)).toBe('secret')
        clearAdminToken()
        expect(getAdminToken()).toBeNull()
    })
})

describe('adminErrorMessage / isAuthError', () => {
    it('formats FastAPI string detail', () => {
        const err = {
            response: { status: 400, data: { detail: 'bad request' } },
            message: 'Request failed',
        }
        expect(adminErrorMessage(err)).toBe('bad request')
    })

    it('formats 422 validation array', () => {
        const err = {
            response: {
                status: 422,
                data: {
                    detail: [{ loc: ['body', 'title'], msg: 'field required' }],
                },
            },
            message: 'x',
        }
        expect(adminErrorMessage(err)).toContain('title: field required')
    })

    it('falls back to status code', () => {
        expect(adminErrorMessage({ response: { status: 500 }, message: 'x' })).toBe(
            'Request failed (500)',
        )
    })

    it('detects 401/403 as auth errors', () => {
        expect(isAuthError({ response: { status: 401 } })).toBe(true)
        expect(isAuthError({ response: { status: 403 } })).toBe(true)
        expect(isAuthError({ response: { status: 404 } })).toBe(false)
    })
})

describe('probeAdminToken', () => {
    afterEach(() => {
        vi.restoreAllMocks()
    })

    it('GETs /admin/catalog with explicit Bearer', async () => {
        const spy = vi.spyOn(adminApi, 'get').mockResolvedValue({ data: [] } as never)
        await probeAdminToken('tok-1')
        expect(spy).toHaveBeenCalledWith(
            '/admin/catalog',
            expect.objectContaining({
                params: { limit: 1, offset: 0 },
                headers: { Authorization: 'Bearer tok-1' },
            }),
        )
    })

    it('rejects when the request fails', async () => {
        vi.spyOn(adminApi, 'get').mockRejectedValue(new Error('denied'))
        await expect(probeAdminToken('bad')).rejects.toThrow('denied')
    })
})

describe('auth-error interceptor', () => {
    afterEach(() => {
        setAdminAuthErrorHandler(null)
        vi.restoreAllMocks()
    })

    it('invokes handler on 401 responses', async () => {
        const handler = vi.fn()
        setAdminAuthErrorHandler(handler)

        const handlers = (
            adminApi.interceptors.response as unknown as {
                handlers: Array<{ rejected?: (e: unknown) => unknown }>
            }
        ).handlers
        const rejected = handlers.find((h) => h.rejected)?.rejected
        expect(rejected).toBeTypeOf('function')

        const err = { response: { status: 401 } }
        await expect(Promise.resolve().then(() => rejected!(err))).rejects.toBe(err)
        expect(handler).toHaveBeenCalledTimes(1)
    })
})
