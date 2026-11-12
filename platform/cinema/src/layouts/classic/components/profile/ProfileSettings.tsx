import { useState } from 'react'
import { toggleTheme, useTheme } from '../../../../lib/theme'

export default function ProfileSettings() {
    const theme = useTheme()
    const [lang, setLang] = useState<'uz' | 'ru'>(() => {
        try {
            return localStorage.getItem('tezkino.lang') === 'ru' ? 'ru' : 'uz'
        } catch {
            return 'uz'
        }
    })

    const pickLang = (next: 'uz' | 'ru') => {
        setLang(next)
        try {
            localStorage.setItem('tezkino.lang', next)
        } catch {
            /* ignore */
        }
    }

    return (
        <section>
            <h1 className="profile-section__title">Sozlamalar</h1>
            <p className="profile-section__lead">Til va ko‘rinish — shu qurilmada saqlanadi.</p>
            <div className="profile-card profile-settings">
                <div className="profile-setting-row">
                    <div>
                        <strong>Til</strong>
                        <p className="profile-meta__sub">Interfeys tili</p>
                    </div>
                    <div className="profile-seg" role="group" aria-label="Til">
                        <button type="button" className={lang === 'uz' ? 'is-active' : ''} onClick={() => pickLang('uz')}>
                            UZ
                        </button>
                        <button type="button" className={lang === 'ru' ? 'is-active' : ''} onClick={() => pickLang('ru')}>
                            RU
                        </button>
                    </div>
                </div>
                <div className="profile-setting-row">
                    <div>
                        <strong>Mavzu</strong>
                        <p className="profile-meta__sub">Katalog uchun kunduzgi / tungi</p>
                    </div>
                    <div className="profile-seg" role="group" aria-label="Mavzu">
                        <button
                            type="button"
                            className={theme === 'light' ? 'is-active' : ''}
                            onClick={() => {
                                if (theme !== 'light') toggleTheme()
                            }}
                        >
                            Kunduz
                        </button>
                        <button
                            type="button"
                            className={theme === 'dark' ? 'is-active' : ''}
                            onClick={() => {
                                if (theme !== 'dark') toggleTheme()
                            }}
                        >
                            Tun
                        </button>
                    </div>
                </div>
            </div>
        </section>
    )
}
