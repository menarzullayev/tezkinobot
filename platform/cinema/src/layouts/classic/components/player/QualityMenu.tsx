import { useEffect, useMemo, useRef, useState } from 'react'
import { formatQualityLabel, qualityBase, sortQualitiesDesc, type Quality } from '../../../../lib/quality'

type Props = {
    quality: Quality
    options: string[]
    onChange: (q: Quality) => void
}

/** Compact quality / server picker for the pro control bar. */
export default function QualityMenu({ quality, options, onChange }: Props) {
    const [open, setOpen] = useState(false)
    const root = useRef<HTMLDivElement>(null)
    const ordered = useMemo(() => sortQualitiesDesc(options), [options])
    const choices: Quality[] = useMemo(() => ['auto', ...ordered], [ordered])
    const multiServerBases = useMemo(() => {
        const counts = new Map<string, number>()
        for (const q of ordered) {
            const b = qualityBase(q)
            counts.set(b, (counts.get(b) ?? 0) + 1)
        }
        return new Set([...counts.entries()].filter(([, n]) => n > 1).map(([b]) => b))
    }, [ordered])

    useEffect(() => {
        if (!open) return
        const onDoc = (e: MouseEvent) => {
            if (!root.current?.contains(e.target as Node)) setOpen(false)
        }
        const onKey = (e: KeyboardEvent) => {
            if (e.key === 'Escape') setOpen(false)
        }
        document.addEventListener('mousedown', onDoc)
        document.addEventListener('keydown', onKey)
        return () => {
            document.removeEventListener('mousedown', onDoc)
            document.removeEventListener('keydown', onKey)
        }
    }, [open])

    const btnLabel = formatQualityLabel(quality, ordered)
    let lastBase = ''

    return (
        <div className={`pro-q${open ? ' is-open' : ''}`} ref={root}>
            <button
                type="button"
                className="pro-q__btn"
                aria-haspopup="listbox"
                aria-expanded={open}
                aria-label="Sifat va server"
                onClick={() => setOpen((v) => !v)}
            >
                {btnLabel}
            </button>
            {open && (
                <ul className="pro-q__menu" role="listbox" aria-label="Sifat va server">
                    {choices.map((q) => {
                        const base = q === 'auto' ? '' : qualityBase(q)
                        const showHead =
                            q !== 'auto' && multiServerBases.has(base) && base !== lastBase
                        if (showHead) lastBase = base
                        return (
                            <li key={q} className="pro-q__item">
                                {showHead && (
                                    <div className="pro-q__group" aria-hidden="true">
                                        {base}
                                    </div>
                                )}
                                <button
                                    type="button"
                                    role="option"
                                    aria-selected={q === quality}
                                    className={`pro-q__opt${q === quality ? ' is-active' : ''}`}
                                    onClick={() => {
                                        onChange(q)
                                        setOpen(false)
                                    }}
                                >
                                    {formatQualityLabel(q, ordered)}
                                </button>
                            </li>
                        )
                    })}
                </ul>
            )}
        </div>
    )
}
