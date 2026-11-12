import { useEffect, useState, type ReactNode } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { CONTENT_TYPES, GENRES, LANGUAGES, RATING_STEPS, yearDecades } from '../lib/taxonomy'
import { hasCut, readArchiveFilters, toggleCut, type ArchiveKey } from '../lib/archiveFilters'
import { contentTypeLabel } from '../../../lib/format'

interface FilterRailProps {
    /** Whether the mobile drawer is open (ignored on desktop where the rail is static). */
    open: boolean
    /** Close the mobile drawer (backdrop click, Escape, and any cut). */
    onClose: () => void
}

const Chevron = () => (
    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M9 6l6 6-6 6" />
    </svg>
)

/**
 * One axis of the finding aid.
 *
 * The tab is the concept's signature device: a mono label that inverts the
 * moment the axis carries a cut. Scanning the rail, the number of light tabs
 * tells you how many cuts are live without reading a single word — which is
 * how an achromatic design communicates state that a hue normally would.
 */
function Facet({
    id,
    label,
    value,
    open,
    onToggle,
    children,
}: {
    id: string
    label: string
    value: string | null
    open: boolean
    onToggle: () => void
    children: ReactNode
}) {
    const on = value !== null
    return (
        <section className={`facet${on ? ' facet--on' : ''}${open ? ' facet--open' : ''}`}>
            <h2>
                <button
                    type="button"
                    className="facet__head"
                    aria-expanded={open}
                    aria-controls={`facet-${id}`}
                    onClick={onToggle}
                >
                    <span className="facet__tab">{label}</span>
                    <span className="facet__value">{value ?? 'barchasi'}</span>
                    <span className="facet__chev" aria-hidden="true">
                        <Chevron />
                    </span>
                </button>
            </h2>
            {open && (
                <div className="facet__body" id={`facet-${id}`}>
                    {children}
                </div>
            )}
        </section>
    )
}

/** A single option row. Selected inverts, and the tick repeats the state without colour. */
function Option({ on, label, note, onPick }: { on: boolean; label: string; note?: string; onPick: () => void }) {
    return (
        <button type="button" className={`opt${on ? ' is-on' : ''}`} aria-pressed={on} onClick={onPick}>
            <span className="opt__tick" aria-hidden="true">
                {on ? '✓' : ''}
            </span>
            <span className="opt__name">{label}</span>
            {note && <span className="opt__note">{note}</span>}
        </button>
    )
}

/**
 * The persistent left rail: the instruments that cut 13 597 titles down to
 * something a person can look at.
 *
 * Every cut is written into the URL, so a filtered view is shareable and
 * survives a reload. Type / genre / year / rating are real server-side cuts;
 * the audio-track cut is applied to loaded rows, and the rail says so rather
 * than pretending otherwise.
 */
export default function FilterRail({ open, onClose }: FilterRailProps) {
    const navigate = useNavigate()
    const [sp] = useSearchParams()
    const f = readArchiveFilters(sp)
    const decades = yearDecades()

    const [openFacet, setOpenFacet] = useState<string | null>('tur')
    const [openDecade, setOpenDecade] = useState<number | null>(() =>
        f.year ? Math.floor(f.year / 10) * 10 : decades[0]?.decade ?? null,
    )

    // Escape closes the mobile drawer (no-op on desktop where it never opens).
    useEffect(() => {
        if (!open) return
        const onKey = (e: KeyboardEvent) => {
            if (e.key === 'Escape') onClose()
        }
        document.addEventListener('keydown', onKey)
        return () => document.removeEventListener('keydown', onKey)
    }, [open, onClose])

    const cut = (key: ArchiveKey, value: string) => {
        navigate(toggleCut(sp, key, value))
        onClose()
    }

    const resetAll = () => {
        // Drop every axis but keep the sort, which is a view preference, not a cut.
        const next = new URLSearchParams()
        const sort = sp.get('sort')
        if (sort) next.set('sort', sort)
        const qs = next.toString()
        navigate(qs ? `/?${qs}` : '/')
        onClose()
    }

    const facet = (id: string) => ({
        open: openFacet === id,
        onToggle: () => setOpenFacet(openFacet === id ? null : id),
    })

    return (
        <>
            {open && <div className="rail__backdrop" onClick={onClose} aria-hidden="true" />}
            <aside className={`rail${open ? ' rail--open' : ''}`} aria-label="Katalog filtrlari">
                <button type="button" className="rail__close" onClick={onClose}>
                    <span>Filtrlar</span>
                    <span aria-hidden="true">✕</span>
                </button>

                <Facet
                    id="tur"
                    label="Tur"
                    value={f.contentType ? contentTypeLabel(f.contentType) : null}
                    {...facet('tur')}
                >
                    {CONTENT_TYPES.map(({ type, label }) => (
                        <Option
                            key={type}
                            on={f.contentType === type}
                            label={label}
                            onPick={() => cut('type', type)}
                        />
                    ))}
                </Facet>

                <Facet id="janr" label="Janr" value={f.genre} {...facet('janr')}>
                    {GENRES.map((g) => (
                        <Option key={g} on={f.genre === g} label={g} onPick={() => cut('genre', g)} />
                    ))}
                </Facet>

                <Facet id="yil" label="Yil" value={f.year ? String(f.year) : null} {...facet('yil')}>
                    {decades.map(({ decade, years }) => (
                        <div key={decade}>
                            <button
                                type="button"
                                className="decade"
                                aria-expanded={openDecade === decade}
                                onClick={() => setOpenDecade(openDecade === decade ? null : decade)}
                            >
                                {decade}-yillar
                            </button>
                            {openDecade === decade && (
                                <div className="years">
                                    {years.map((y) => (
                                        <button
                                            key={y}
                                            type="button"
                                            className={`year${f.year === y ? ' is-on' : ''}`}
                                            aria-pressed={f.year === y}
                                            onClick={() => cut('year', String(y))}
                                        >
                                            {y}
                                        </button>
                                    ))}
                                </div>
                            )}
                        </div>
                    ))}
                </Facet>

                <Facet
                    id="reyting"
                    label="Reyting"
                    value={f.rating ? `${f.rating},0+` : null}
                    {...facet('reyting')}
                >
                    {RATING_STEPS.map((r) => (
                        <Option
                            key={r.value}
                            on={f.rating === r.value}
                            label={r.label}
                            onPick={() => cut('rating', String(r.value))}
                        />
                    ))}
                    <p className="rail__note">Katalogning kichik qismida reyting bor.</p>
                </Facet>

                <Facet
                    id="til"
                    label="Ovoz"
                    value={f.lang ? (LANGUAGES.find((l) => l.value === f.lang)?.label ?? f.lang) : null}
                    {...facet('til')}
                >
                    {LANGUAGES.map((l) => (
                        <Option
                            key={l.value}
                            on={f.lang === l.value}
                            label={l.label}
                            onPick={() => cut('lang', l.value)}
                        />
                    ))}
                    <p className="rail__note">Ovoz yuklangan natijalar ustida qo'llanadi.</p>
                </Facet>

                {hasCut(f) && (
                    <button type="button" className="rail__reset" onClick={resetAll}>
                        Barcha filtrlarni tozalash
                    </button>
                )}
            </aside>
        </>
    )
}
