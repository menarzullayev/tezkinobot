import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'

/**
 * The film code, set as a TICKET STAMP — Concept A's signature.
 *
 * The funnel is Instagram reel → film code → bot → gate → watch, so the code is the
 * product's central object, not a metadata field. It gets the one typographic voice
 * nothing else on the page uses (monospace, uppercase, wide tracking) inside a teal
 * hairline over translucent black, so it reads as a stub torn off a ticket. On a poster
 * it sits in the bottom-left corner; on the title screen it enlarges, grows perforated
 * edges, and copies to the clipboard when clicked.
 */

/** Anything the code can be read off — a catalog list item or a full detail. */
interface CodeSource {
    numeric_id: number
    custom_code?: string | null
    /** ADR-024 #8: the canonical DIRECT reel code. Present on details, absent on list items. */
    direct_code?: string | null
}

/** The public code for a title: the canonical reel code, else a vanity code, else the numeric id. */
export function filmCode(item: CodeSource): string {
    return String(item.direct_code ?? item.custom_code ?? item.numeric_id)
}

interface CodeStampProps {
    code: string
    /** Full-size, perforated variant for the title screen. */
    large?: boolean
    /** Render as a button that copies the code. */
    copyable?: boolean
    className?: string
}

export default function CodeStamp({ code, large = false, copyable = false, className }: CodeStampProps) {
    const [copied, setCopied] = useState(false)

    useEffect(() => {
        if (!copied) return
        const t = window.setTimeout(() => setCopied(false), 2000)
        return () => window.clearTimeout(t)
    }, [copied])

    const cls = ['stamp', large ? 'stamp--lg' : '', className ?? ''].filter(Boolean).join(' ')
    const body = (
        <>
            <span className="stamp__k">Kod</span>
            {code}
        </>
    )

    if (!copyable) {
        return <span className={cls}>{body}</span>
    }

    const copy = async () => {
        try {
            await navigator.clipboard.writeText(code)
            setCopied(true)
        } catch {
            // Clipboard blocked (insecure origin, denied permission) — the code stays on screen
            // and can still be read or selected, so there is nothing to recover from.
        }
    }

    return (
        <span className="stamp-wrap">
            <button type="button" className={cls} onClick={copy} aria-label={`Film kodi ${code} — nusxalash`}>
                {body}
            </button>
            {copied && <span className="stamp-note">nusxalandi</span>}
            {copied &&
                createPortal(
                    <div className="toast" role="status">
                        Kod nusxalandi
                    </div>,
                    document.body,
                )}
        </span>
    )
}
