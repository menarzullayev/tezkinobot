import TelegramLogin from '../../../../components/TelegramLogin'
import type { WebUser } from '../../../../lib/webSession'
import { CANONICAL_WEB_ORIGIN, canonicalProfileUrl, isLoginWidgetHost } from '../../../../lib/loginHost'

const BOT_USERNAME = (import.meta.env.VITE_BOT_USERNAME as string | undefined) ?? 'tezkinotopbot'

interface Props {
    onSuccess: (user: WebUser) => void
}

export default function ProfileLoginGate({ onSuccess }: Props) {
    const widgetOk = isLoginWidgetHost()
    const continueUrl = canonicalProfileUrl(`${window.location.pathname}${window.location.search}`)

    return (
        <div className="profile-gate">
            <div className="profile-gate__card">
                <h1>Hisobingizga kiring</h1>
                <p>
                    Sevimlilar, davom ettirish va oila profillari Telegram orqali saqlanadi. Bir marta
                    kiring — barcha qurilmalarda sinxron.
                </p>
                {widgetOk ? (
                    <TelegramLogin botUsername={BOT_USERNAME} onSuccess={onSuccess} />
                ) : (
                    <div className="tglogin">
                        <p className="tglogin__note">
                            Telegram kirish faqat asosiy domen orqali ishlaydi (
                            {CANONICAL_WEB_ORIGIN.replace(/^https:\/\//, '')}). Preview / pages.dev
                            manzilida widget ochilmaydi.
                        </p>
                        <a className="profile-btn profile-btn--primary" href={continueUrl}>
                            Asosiy saytda kirish
                        </a>
                        <p className="tglogin__note">
                            Kirgach cookie API domenida saqlanadi — keyin preview’ga qaytsangiz ham
                            hisob ochiq qoladi.
                        </p>
                    </div>
                )}
            </div>
        </div>
    )
}
