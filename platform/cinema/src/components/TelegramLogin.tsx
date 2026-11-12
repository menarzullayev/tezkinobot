import { useEffect, useRef, useState } from 'react'
import { loginWithWidget, type TelegramWidgetPayload, type WebUser } from '../lib/webSession'

/**
 * Telegram Login Widget button (ADR-025).
 *
 * Callback mode, not redirect mode — that is condition 4 of the ADR. In redirect mode Telegram puts
 * the signed payload in the URL query string, where it lands in browser history, the Referer header
 * and server logs, and where the user can copy it straight out of the address bar. The callback keeps
 * it in memory just long enough to POST it, and the server spends it for an httpOnly cookie.
 */

declare global {
    interface Window {
        [key: string]: unknown
    }
}

const WIDGET_SRC = 'https://telegram.org/js/telegram-widget.js?22'

interface Props {
    botUsername: string
    onSuccess?: (user: WebUser) => void
}

export default function TelegramLogin({ botUsername, onSuccess }: Props) {
    const host = useRef<HTMLDivElement>(null)
    const [error, setError] = useState<string | null>(null)
    const [busy, setBusy] = useState(false)

    useEffect(() => {
        const mount = host.current
        if (!mount || !botUsername) return

        // The widget calls a function by NAME off `window`, so it needs a global. Unique per mount so
        // two widgets never fight, and removed on cleanup rather than left dangling.
        const callbackName = `onTelegramAuth_${Math.random().toString(36).slice(2)}`
        window[callbackName] = async (payload: TelegramWidgetPayload) => {
            setBusy(true)
            setError(null)
            try {
                const user = await loginWithWidget(payload)
                onSuccess?.(user)
            } catch {
                // The payload is single-use and short-lived, so there is nothing to retry with — the
                // only way forward is a fresh tap on the widget.
                setError('Kirish tasdiqlanmadi. Qaytadan urinib ko‘ring.')
            } finally {
                setBusy(false)
            }
        }

        const script = document.createElement('script')
        script.src = WIDGET_SRC
        script.async = true
        script.setAttribute('data-telegram-login', botUsername)
        script.setAttribute('data-size', 'large')
        script.setAttribute('data-radius', '10')
        script.setAttribute('data-userpic', 'false')
        script.setAttribute('data-onauth', `${callbackName}(user)`)
        script.setAttribute('data-request-access', 'write')
        mount.appendChild(script)

        return () => {
            delete window[callbackName]
            mount.replaceChildren()
        }
    }, [botUsername, onSuccess])

    return (
        <div className="tglogin">
            <div ref={host} aria-busy={busy} />
            {busy && <p className="tglogin__note">Tekshirilmoqda…</p>}
            {error && (
                <p className="tglogin__error" role="alert">
                    {error}
                </p>
            )}
        </div>
    )
}
