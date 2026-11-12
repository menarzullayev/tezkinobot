import TelegramLogin from '../../../components/TelegramLogin'
import type { WebUser } from '../../../lib/webSession'
import { rememberWebUser } from '../../../lib/webSession'
import { CANONICAL_WEB_ORIGIN, canonicalProfileUrl, isLoginWidgetHost } from '../../../lib/loginHost'

const BOT_USERNAME = (import.meta.env.VITE_BOT_USERNAME as string | undefined) ?? 'tezkinotopbot'

type Props = {
    open: boolean
    title?: string
    note?: string
    onClose: () => void
    onSuccess?: (user: WebUser) => void
}

/** Compact login gate for vote/comment actions (browser); Mini App already has identity. */
export default function LoginModal({ open, title, note, onClose, onSuccess }: Props) {
    if (!open) return null
    const widgetOk = isLoginWidgetHost()
    return (
        <div className="login-modal" role="dialog" aria-modal="true" aria-label={title ?? 'Kirish'}>
            <button type="button" className="login-modal__scrim" aria-label="Yopish" onClick={onClose} />
            <div className="login-modal__card glass glass--clear glass--thick" data-glass>
                <h2>{title ?? 'Hisobingizga kiring'}</h2>
                <p>
                    {note ??
                        'Baholash va fikr qoldirish uchun Telegram orqali kiring. Mini App ichida avtomatik tanilanadi.'}
                </p>
                {widgetOk ? (
                    <TelegramLogin
                        botUsername={BOT_USERNAME}
                        onSuccess={(user) => {
                            rememberWebUser(user)
                            onSuccess?.(user)
                            onClose()
                        }}
                    />
                ) : (
                    <p className="tglogin__note">
                        Telegram kirish faqat{' '}
                        <a href={canonicalProfileUrl('/profile')}>{CANONICAL_WEB_ORIGIN.replace(/^https:\/\//, '')}</a>{' '}
                        orqali.
                    </p>
                )}
                <button type="button" className="login-modal__cancel" onClick={onClose}>
                    Bekor qilish
                </button>
            </div>
        </div>
    )
}
