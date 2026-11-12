import { useCallback, useEffect, useRef, useState } from 'react'
import { LAYOUTS } from '../layouts'
import { OPEN_PICKER_EVENT, setAppearance, useAppearance } from '../lib/appearance'
import { toggleTheme, useTheme } from '../lib/theme'
import { SKINS } from '../skins/registry'
import './appearancePicker.css'

/**
 * The one shared "Ko'rinish" dialog (layout + skin + light/dark). Mounted once in AppRoot, opened by any layout's
 * `AppearanceButton` through a window event or by the `/appearance` deep link. Changes apply live; there is no
 * confirm step. It deliberately uses its own neutral palette (`ap-*`) so it stays readable on every layout × skin.
 */
export default function AppearancePicker() {
    const [open, setOpen] = useState(false)
    const appearance = useAppearance()
    const theme = useTheme()
    const panelRef = useRef<HTMLDivElement>(null)
    const returnFocus = useRef<HTMLElement | null>(null)

    const show = useCallback(() => {
        returnFocus.current = document.activeElement as HTMLElement | null
        setOpen(true)
    }, [])
    const hide = useCallback(() => {
        setOpen(false)
        returnFocus.current?.focus?.()
    }, [])

    useEffect(() => {
        window.addEventListener(OPEN_PICKER_EVENT, show)
        return () => window.removeEventListener(OPEN_PICKER_EVENT, show)
    }, [show])

    useEffect(() => {
        if (!open) return
        const onKey = (e: KeyboardEvent) => {
            if (e.key === 'Escape') {
                e.preventDefault()
                hide()
            } else if (e.key === 'Tab' && panelRef.current) {
                // Minimal focus trap: keep Tab inside the dialog.
                const nodes = panelRef.current.querySelectorAll<HTMLElement>('button, [href], input, [tabindex]:not([tabindex="-1"])')
                if (nodes.length === 0) return
                const first = nodes[0]
                const last = nodes[nodes.length - 1]
                if (e.shiftKey && document.activeElement === first) {
                    e.preventDefault()
                    last.focus()
                } else if (!e.shiftKey && document.activeElement === last) {
                    e.preventDefault()
                    first.focus()
                }
            }
        }
        document.addEventListener('keydown', onKey)
        const prev = document.body.style.overflow
        document.body.style.overflow = 'hidden'
        panelRef.current?.querySelector<HTMLElement>('[aria-checked="true"]')?.focus()
        return () => {
            document.removeEventListener('keydown', onKey)
            document.body.style.overflow = prev
        }
    }, [open, hide])

    if (!open) return null

    return (
        <div className="ap-scrim" onMouseDown={(e) => e.target === e.currentTarget && hide()}>
            <div className="ap" role="dialog" aria-modal="true" aria-labelledby="ap-title" ref={panelRef}>
                <header className="ap__head">
                    <h2 id="ap-title">Ko&apos;rinish</h2>
                    <button type="button" className="ap__x" onClick={hide} aria-label="Yopish">
                        ×
                    </button>
                </header>

                <section aria-labelledby="ap-layout">
                    <h3 id="ap-layout">Joylashuv</h3>
                    <div className="ap__layouts" role="radiogroup" aria-labelledby="ap-layout">
                        {LAYOUTS.map((l) => {
                            const on = appearance.layout === l.id
                            return (
                                <button
                                    key={l.id}
                                    type="button"
                                    role="radio"
                                    aria-checked={on}
                                    className={`ap__card${on ? ' is-on' : ''}`}
                                    onClick={() => setAppearance({ layout: l.id })}
                                >
                                    <span className={`ap__thumb ap__thumb--${l.id}`} aria-hidden="true">
                                        <i />
                                        <i />
                                        <i />
                                    </span>
                                    <strong>{l.label.uz}</strong>
                                    <small>{l.blurb.uz}</small>
                                </button>
                            )
                        })}
                    </div>
                </section>

                <section aria-labelledby="ap-skin">
                    <h3 id="ap-skin">Uslub</h3>
                    <div className="ap__skins" role="radiogroup" aria-labelledby="ap-skin">
                        {SKINS.map((s) => {
                            const on = appearance.skin === s.id
                            return (
                                <button
                                    key={s.id}
                                    type="button"
                                    role="radio"
                                    aria-checked={on}
                                    className={`ap__skin${on ? ' is-on' : ''}`}
                                    onClick={() => setAppearance({ skin: s.id })}
                                >
                                    <span className="ap__swatch" aria-hidden="true" style={{ background: s.swatch.bg }}>
                                        <b style={{ background: s.swatch.ink }} />
                                        <b style={{ background: s.swatch.accent }} />
                                    </span>
                                    <strong>{s.label.uz}</strong>
                                    <small>{s.blurb.uz}</small>
                                </button>
                            )
                        })}
                    </div>
                </section>

                <footer className="ap__foot">
                    <div className="ap__mode" role="group" aria-label="Yorug' yoki qorong'u">
                        <button type="button" className={theme === 'light' ? 'is-on' : ''} aria-pressed={theme === 'light'} onClick={() => theme !== 'light' && toggleTheme()}>
                            Kunduzgi
                        </button>
                        <button type="button" className={theme === 'dark' ? 'is-on' : ''} aria-pressed={theme === 'dark'} onClick={() => theme !== 'dark' && toggleTheme()}>
                            Tungi
                        </button>
                    </div>
                    <button type="button" className="ap__reset" onClick={() => setAppearance({ layout: 'classic', skin: 'native' })}>
                        Asl holatga qaytarish
                    </button>
                </footer>
            </div>
        </div>
    )
}
