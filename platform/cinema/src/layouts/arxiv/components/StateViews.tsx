import type { ReactNode } from 'react'

/**
 * Empty / error / not-found block.
 *
 * The archive states its condition rather than performing one: a small mono
 * mark instead of an emoji, then what happened and what to do about it.
 */
export function StateView({
    mark,
    title,
    text,
    action,
    level = 2,
}: {
    /** Short mono marker, e.g. "bo'sh kesim". */
    mark: string
    title: string
    text?: string
    action?: ReactNode
    /** Heading level. Use 1 when the state IS the page (404); 2 inside a titled page. */
    level?: 1 | 2
}) {
    const Heading = level === 1 ? 'h1' : 'h2'
    return (
        <div className="state">
            <p className="state__mark">{mark}</p>
            <Heading className="state__title">{title}</Heading>
            {text && <p className="state__text">{text}</p>}
            {action && <div className="state__action">{action}</div>}
        </div>
    )
}
