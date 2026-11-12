import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { useCatalogByCode, useCatalogSearchInfinite, type CatalogItem } from '../../../lib/api'
import { codeHref } from '../lib/code'
import TicketRow from './TicketRow'

/** How long to wait after the last keystroke before asking the API. */
const DEBOUNCE_MS = 220
/** Results shown under the bar. A kiosk answers, it does not present a catalogue. */
const MAX_RESULTS = 8

const DIGITS = /^\d+$/

/** Ignore the global "/" shortcut while the visitor is already typing somewhere. */
function isTypingTarget(el: EventTarget | null): boolean {
    if (!(el instanceof HTMLElement)) return false
    const tag = el.tagName
    return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el.isContentEditable
}

/**
 * The spine of Concept B — one command line, waiting for a code.
 *
 * Digits resolve straight to a ticket (`/code/:numericId`, via `useCatalogByCode`); anything else
 * searches the catalog live (`useCatalogSearchInfinite`). Both are the app's existing hooks — the
 * bar adds no endpoint, it only changes who the interface is waiting for.
 *
 * Keyboard: "/" focuses it from anywhere, ↑/↓ walk the results, Enter opens, Esc clears. Exposed
 * as an ARIA 1.2 combobox over a listbox so the same walk works under a screen reader, with the
 * status line as a polite live region reporting what the kiosk found.
 */
export default function CommandBar() {
    const navigate = useNavigate()
    const inputRef = useRef<HTMLInputElement>(null)
    const [value, setValue] = useState('')
    const [query, setQuery] = useState('')
    const [active, setActive] = useState(-1)

    const trimmed = query.trim()
    const isCode = DIGITS.test(trimmed)
    const codeNumber = isCode ? Number(trimmed) : 0

    // Debounce the field into `query` so a fast typist fires one request, not ten.
    useEffect(() => {
        const t = window.setTimeout(() => setQuery(value), DEBOUNCE_MS)
        return () => window.clearTimeout(t)
    }, [value])

    // Two lookups, one bar. Each hook self-disables when it is not the active mode
    // (`useCatalogByCode` needs a positive number, `useCatalogSearchInfinite` a non-empty string),
    // so exactly one request is ever in flight.
    const byCode = useCatalogByCode(codeNumber)
    const search = useCatalogSearchInfinite(isCode ? '' : trimmed)

    const results: CatalogItem[] = useMemo(() => {
        if (isCode) return byCode.data ? [byCode.data] : []
        return (search.data?.pages[0]?.items ?? []).slice(0, MAX_RESULTS)
    }, [isCode, byCode.data, search.data])

    const busy = isCode ? byCode.isFetching : search.isFetching
    const open = trimmed.length > 0 && results.length > 0
    const activeId = open && active >= 0 ? `cmd-opt-${active}` : undefined

    // A changed result set invalidates the highlight — never leave it pointing past the end.
    useEffect(() => {
        setActive(-1)
    }, [trimmed])

    // "/" focuses the bar from anywhere on the page — the kiosk is always one key away.
    useEffect(() => {
        const onKey = (e: globalThis.KeyboardEvent) => {
            if (e.key !== '/' || e.metaKey || e.ctrlKey || e.altKey) return
            if (isTypingTarget(e.target)) return
            e.preventDefault()
            inputRef.current?.focus()
        }
        window.addEventListener('keydown', onKey)
        return () => window.removeEventListener('keydown', onKey)
    }, [])

    /** Empty the kiosk so coming back to browse starts from a blank command line. */
    const reset = () => {
        setValue('')
        setQuery('')
        setActive(-1)
    }

    const go = (href: string) => {
        reset()
        inputRef.current?.blur()
        navigate(href)
    }

    const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            if (!open) return
            e.preventDefault()
            const step = e.key === 'ArrowDown' ? 1 : -1
            const next = active + step
            // Wrap through -1 (= "nothing highlighted"), so ↑ from the top returns to the field.
            setActive(next < -1 ? results.length - 1 : next >= results.length ? -1 : next)
            return
        }
        if (e.key === 'Enter') {
            e.preventDefault()
            const picked = active >= 0 ? results[active] : undefined
            if (picked) return go(codeHref(picked))
            // A bare code goes straight to its ticket, even before the lookup settles — the route
            // resolves it again and shows its own not-found state if the code does not exist.
            if (isCode && codeNumber > 0) return go(`/code/${codeNumber}`)
            if (trimmed) return go(`/search?q=${encodeURIComponent(trimmed)}`)
            return
        }
        if (e.key === 'Escape') {
            e.preventDefault()
            if (value) {
                setValue('')
                setQuery('')
                setActive(-1)
            } else {
                inputRef.current?.blur()
            }
        }
    }

    const status = (() => {
        if (!trimmed) return 'Kod raqamini yoki film nomini kiriting'
        if (busy) return isCode ? 'Kod tekshirilmoqda…' : 'Qidirilmoqda…'
        if (isCode) {
            if (byCode.isError) return 'Bunday kod topilmadi'
            return byCode.data ? 'Kod topildi — Enter bosing' : 'Kod tekshirilmoqda…'
        }
        if (search.isError) return 'Qidiruvda xatolik'
        if (results.length === 0) return 'Natija topilmadi'
        return `${results.length} ta natija${search.hasNextPage ? '+' : ''} — ↑ ↓ bilan tanlang`
    })()

    return (
        <section className="cmd" aria-labelledby="cmd-sign">
            {/* The sign over the ticket window — and the page's only h1, since this concept
                has no hero to carry one. */}
            <h1 className="cmd__sign" id="cmd-sign">
                Kod kassasi
            </h1>
            <p className="cmd__lede">
                Reeldan kod bilan keldingizmi? Shu yerga kiriting — biletingiz ochiladi.
            </p>

            <div className={`cmd__box${isCode ? ' is-code' : ''}`}>
                <span className="cmd__caret" aria-hidden="true">
                    ▸
                </span>
                <input
                    ref={inputRef}
                    className="cmd__input"
                    type="text"
                    role="combobox"
                    inputMode="search"
                    autoComplete="off"
                    spellCheck={false}
                    aria-expanded={open}
                    aria-controls="cmd-list"
                    aria-autocomplete="list"
                    aria-activedescendant={activeId}
                    aria-describedby="cmd-status"
                    aria-label="Kod yoki nom"
                    placeholder="Kod yoki nom kiriting"
                    value={value}
                    onChange={(e) => setValue(e.target.value)}
                    onKeyDown={onKeyDown}
                />
                {value ? (
                    <button
                        type="button"
                        className="cmd__clear"
                        aria-label="Tozalash"
                        onClick={() => {
                            setValue('')
                            setQuery('')
                            setActive(-1)
                            inputRef.current?.focus()
                        }}
                    >
                        ✕
                    </button>
                ) : (
                    <kbd className="cmd__kbd" aria-hidden="true">
                        /
                    </kbd>
                )}
            </div>

            <p className="cmd__status" id="cmd-status" role="status">
                {status}
            </p>

            <div className="cmd__list" id="cmd-list" role="listbox" aria-label="Natijalar" hidden={!open}>
                {results.map((item, i) => (
                    <TicketRow
                        key={item.id}
                        item={item}
                        compact
                        optionId={`cmd-opt-${i}`}
                        active={i === active}
                        // The <Link> inside performs the navigation; this only empties the bar.
                        onOpen={reset}
                    />
                ))}
            </div>
        </section>
    )
}
