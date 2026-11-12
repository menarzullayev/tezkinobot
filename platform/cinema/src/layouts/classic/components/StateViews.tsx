import type { ReactNode } from 'react'

/** Full-width message block for empty / error / not-found states. */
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

/** Shimmer placeholder for a single catalog card. */
export function CardSkeleton() {
    return (
        <div className="card" aria-hidden="true">
            <div className="skeleton skeleton--poster" />
            <div className="skeleton skeleton--line" />
            <div className="skeleton skeleton--line short" />
        </div>
    )
}

/** A grid of card skeletons for loading states. */
export function GridSkeleton({ count = 12 }: { count?: number }) {
    return (
        <div className="grid">
            {Array.from({ length: count }).map((_, i) => (
                <CardSkeleton key={i} />
            ))}
        </div>
    )
}
