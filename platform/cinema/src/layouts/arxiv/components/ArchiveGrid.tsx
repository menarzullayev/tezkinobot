import { useEffect, useRef } from 'react'
import type { CatalogItem } from '../../../lib/api'
import PosterCard from './PosterCard'

interface ArchiveGridProps {
    items: CatalogItem[]
    /** Whether another page exists behind the current one. */
    hasMore: boolean
    /** A page request is in flight. */
    loadingMore: boolean
    /** Ask for the next page. */
    onMore: () => void
    /** Optional 0–100 progress per item id (Continue list). */
    progressById?: Record<number, number>
}

/** Poster placeholders while the first page resolves. */
export function GridSkeleton({ count = 24 }: { count?: number }) {
    return (
        <div className="grid" aria-hidden="true">
            {Array.from({ length: count }).map((_, i) => (
                <div key={i} className="skel skel--poster" />
            ))}
        </div>
    )
}

/**
 * The dense grid: 7–9 columns at 1440px, paging in as you scroll.
 *
 * The sentinel handles the mouse; the button below it handles the keyboard and
 * anyone whose browser has no IntersectionObserver. Both call the same loader,
 * so the list is never a dead end for a keyboard user.
 */
export default function ArchiveGrid({ items, hasMore, loadingMore, onMore, progressById }: ArchiveGridProps) {
    const sentinel = useRef<HTMLDivElement>(null)

    useEffect(() => {
        const node = sentinel.current
        if (!node || !hasMore || typeof IntersectionObserver === 'undefined') return
        const io = new IntersectionObserver(
            (entries) => {
                if (entries.some((e) => e.isIntersecting)) onMore()
            },
            { rootMargin: '600px 0px' },
        )
        io.observe(node)
        return () => io.disconnect()
    }, [hasMore, onMore, items.length])

    return (
        <div className="grid">
            {/* Card titles are h3, so the grid names itself for screen readers and the
                heading order stays continuous under each page's h1. */}
            <h2 className="sr-only">Natijalar</h2>
            {items.map((item) => (
                <PosterCard key={item.id} item={item} progress={progressById?.[item.id]} />
            ))}

            {hasMore ? (
                <div className="more" ref={sentinel}>
                    <button type="button" className="more__btn" disabled={loadingMore} onClick={onMore}>
                        {loadingMore ? 'Yuklanmoqda…' : 'Yana yuklash'}
                    </button>
                </div>
            ) : (
                items.length > 0 && <p className="end">ro'yxat tugadi</p>
            )}
        </div>
    )
}
