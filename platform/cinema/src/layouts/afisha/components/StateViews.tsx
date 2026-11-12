import type { ReactNode } from 'react'

/** Message block for empty / error / not-found states. */
export function StateView({
    emoji,
    title,
    message,
    action,
}: {
    emoji: string
    title: string
    message?: string
    action?: ReactNode
}) {
    return (
        <div className="state">
            <div className="state__emoji" aria-hidden="true">
                {emoji}
            </div>
            <h2>{title}</h2>
            {message && <p>{message}</p>}
            {action}
        </div>
    )
}

/** A grid of poster-shaped skeletons for loading states. */
export function PosterGridSkeleton({ count = 12 }: { count?: number }) {
    return (
        <div className="pgrid pgrid--skel" aria-hidden="true">
            {Array.from({ length: count }).map((_, i) => (
                <div key={i} className="skeleton" />
            ))}
        </div>
    )
}
