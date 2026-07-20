import { describe, expect, it } from 'vitest'
import { TicketError } from './api'
import { gateActions, gateMessage } from './gate'

/** Small builder so each case reads as "what the backend returned". */
function err(
    status: number,
    requiredAction: TicketError['requiredAction'] = null,
    channelUrl: string | null = null,
    botUrl: string | null = null,
): TicketError {
    return new TicketError(status, 'x', requiredAction, channelUrl, botUrl)
}

describe('gateMessage — Uzbek copy per outcome', () => {
    it('404 → content missing', () => {
        expect(gateMessage(err(404)).title).toBe('Kontent topilmadi')
    })

    it('429 → gentle "wait a moment"', () => {
        const m = gateMessage(err(429))
        expect(m.title).toBe('Biroz kuting')
        expect(m.note).toMatch(/qayta tekshiring/i)
    })

    it('403 join_channel → asks to join then verify', () => {
        const m = gateMessage(err(403, 'join_channel'))
        expect(m.title).toMatch(/kanalga a'zo/i)
        expect(m.note).toMatch(/Tekshirish/)
    })

    it('403 login / premium / purchase → distinct copy', () => {
        expect(gateMessage(err(403, 'login')).title).toMatch(/Telegram’da oching/i)
        expect(gateMessage(err(403, 'premium_required')).title).toMatch(/Premium/)
        expect(gateMessage(err(403, 'purchase_required')).title).toMatch(/sotib olish/i)
    })

    it('bare 403 and network (status 0) → generic copy', () => {
        expect(gateMessage(err(403, null)).title).toBe("Tomosha uchun ruxsat yo'q")
        expect(gateMessage(err(0)).title).toBe('Xatolik yuz berdi')
    })
})

describe('gateActions — which buttons the gate shows', () => {
    it('join_channel WITH channel_url → join button + "Tekshirish" verify label', () => {
        const a = gateActions(err(403, 'join_channel', 'https://t.me/tezkino'))
        expect(a.isJoin).toBe(true)
        expect(a.joinUrl).toBe('https://t.me/tezkino')
        expect(a.canRetry).toBe(true)
        expect(a.verifyLabel).toBe('✅ Tekshirish')
        expect(a.verifyBusyLabel).toBe('Tekshirilmoqda…')
    })

    it('join_channel WITHOUT channel_url (dev/absent) → hide join, keep verify', () => {
        const a = gateActions(err(403, 'join_channel', null))
        expect(a.isJoin).toBe(true)
        expect(a.joinUrl).toBeNull()
        expect(a.canRetry).toBe(true)
    })

    it('join_channel with blank/whitespace channel_url → hide join', () => {
        expect(gateActions(err(403, 'join_channel', '   ')).joinUrl).toBeNull()
    })

    it('network / 429 → generic retry, no join button', () => {
        for (const e of [err(0), err(429)]) {
            const a = gateActions(e)
            expect(a.isJoin).toBe(false)
            expect(a.joinUrl).toBeNull()
            expect(a.openUrl).toBeNull()
            expect(a.canRetry).toBe(true)
            expect(a.verifyLabel).toBe('Qayta urinish')
        }
    })

    it('login WITH bot_url → "open in Telegram" link and NO retry', () => {
        // A browser has no initData, so retrying a LOGIN gate can never succeed — offering the button
        // would be a loop. The only useful affordance is leaving for Telegram.
        const a = gateActions(err(403, 'login', null, 'https://t.me/tezkinotopbot'))
        expect(a.openUrl).toBe('https://t.me/tezkinotopbot')
        expect(a.canRetry).toBe(false)
        expect(a.isJoin).toBe(false)
        expect(a.joinUrl).toBeNull()
    })

    it('login WITHOUT bot_url (dev/absent) → no link, still no futile retry', () => {
        for (const missing of [null, '   ']) {
            const a = gateActions(err(403, 'login', null, missing))
            expect(a.openUrl).toBeNull()
            expect(a.canRetry).toBe(false)
        }
    })

    it('bot_url on a NON-login outcome is ignored', () => {
        expect(gateActions(err(403, 'join_channel', 'https://t.me/c', 'https://t.me/b')).openUrl).toBeNull()
        expect(gateActions(err(429, null, null, 'https://t.me/b')).openUrl).toBeNull()
    })

    it('404 / premium / purchase → no retry button (terminal)', () => {
        expect(gateActions(err(404)).canRetry).toBe(false)
        expect(gateActions(err(403, 'premium_required')).canRetry).toBe(false)
        expect(gateActions(err(403, 'purchase_required')).canRetry).toBe(false)
    })
})
