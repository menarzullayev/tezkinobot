import type { ReactNode } from 'react'

/**
 * Empty / error / not-found block.
 *
 * A kiosk states the situation and offers the next move — no illustration, no apology, no emoji
 * slot. The copy carries the whole message.
 */
export function StateView({
    title,
    message,
    action,
}: {
    title: string
    message?: string
    action?: ReactNode
}) {
    return (
        <div className="state">
            <p className="state__title">{title}</p>
            {message && <p className="state__text">{message}</p>}
            {action}
        </div>
    )
}

/** Placeholder rows for a loading board. */
export function BoardSkeleton({ count = 6 }: { count?: number }) {
    return (
        <div className="board__rows" aria-hidden="true">
            {Array.from({ length: count }).map((_, i) => (
                <div key={i} className="skel skel--row" />
            ))}
        </div>
    )
}
