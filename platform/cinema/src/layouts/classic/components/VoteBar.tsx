import { useCallback, useEffect, useState } from 'react'
import type { Engagement, VoteValue } from '../../../lib/api'
import { fetchEngagement, putVote } from '../../../lib/engagement'
import { hasIdentity } from '../../../lib/identity'
import { hapticImpact } from '../../../lib/telegram'
import LoginModal from './LoginModal'

type Props = {
    contentId: number
    initialLikes?: number
    initialDislikes?: number
}

function ThumbUp({ filled }: { filled: boolean }) {
    return (
        <svg width="16" height="16" viewBox="0 0 24 24" fill={filled ? 'currentColor' : 'none'} stroke="currentColor" strokeWidth="1.9" aria-hidden="true">
            <path d="M14 9V5a3 3 0 0 0-3-3l-4 9v11h11.28a2 2 0 0 0 2-1.7l1.38-9a2 2 0 0 0-2-2.3H14zM7 22H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3" />
        </svg>
    )
}

function ThumbDown({ filled }: { filled: boolean }) {
    return (
        <svg width="16" height="16" viewBox="0 0 24 24" fill={filled ? 'currentColor' : 'none'} stroke="currentColor" strokeWidth="1.9" aria-hidden="true">
            <path d="M10 15v4a3 3 0 0 0 3 3l4-9V2H5.72a2 2 0 0 0-2 1.7l-1.38 9a2 2 0 0 0 2 2.3H10zM17 2h2.67A2.31 2.31 0 0 1 22 4v7a2.31 2.31 0 0 1-2.33 2H17" />
        </svg>
    )
}

export default function VoteBar({ contentId, initialLikes = 0, initialDislikes = 0 }: Props) {
    const [eng, setEng] = useState<Engagement>({
        likes: initialLikes,
        dislikes: initialDislikes,
        comments_count: 0,
        my_vote: null,
    })
    const [busy, setBusy] = useState(false)
    const [loginOpen, setLoginOpen] = useState(false)
    const [pending, setPending] = useState<VoteValue | null>(null)

    useEffect(() => {
        let cancelled = false
        void fetchEngagement(contentId)
            .then((data) => {
                if (!cancelled) setEng(data)
            })
            .catch(() => {})
        return () => {
            cancelled = true
        }
    }, [contentId])

    const applyVote = useCallback(
        async (next: VoteValue | null) => {
            if (busy) return
            setBusy(true)
            const prev = eng
            // Optimistic: toggle same value clears.
            const optimisticVote = next
            let likes = prev.likes
            let dislikes = prev.dislikes
            if (prev.my_vote === 'like') likes -= 1
            if (prev.my_vote === 'dislike') dislikes -= 1
            if (optimisticVote === 'like') likes += 1
            if (optimisticVote === 'dislike') dislikes += 1
            setEng({ ...prev, likes: Math.max(0, likes), dislikes: Math.max(0, dislikes), my_vote: optimisticVote })
            try {
                const data = await putVote(contentId, next)
                setEng(data)
            } catch (e) {
                setEng(prev)
                const code = (e as { code?: string; response?: { status?: number } })?.code
                const status = (e as { response?: { status?: number } })?.response?.status
                if (code === 'auth_required' || status === 401) {
                    setPending(next)
                    setLoginOpen(true)
                }
            } finally {
                setBusy(false)
            }
        },
        [busy, contentId, eng],
    )

    const onClick = (value: VoteValue) => {
        hapticImpact('light')
        if (!hasIdentity()) {
            setPending(value)
            setLoginOpen(true)
            return
        }
        const next = eng.my_vote === value ? null : value
        void applyVote(next)
    }

    return (
        <>
            <button
                type="button"
                className={`tact${eng.my_vote === 'like' ? ' tact--active' : ''}`}
                aria-label="Yoqdi"
                aria-pressed={eng.my_vote === 'like'}
                disabled={busy}
                onClick={() => onClick('like')}
            >
                <ThumbUp filled={eng.my_vote === 'like'} />
                {eng.likes}
            </button>
            <button
                type="button"
                className={`tact${eng.my_vote === 'dislike' ? ' tact--active' : ''}`}
                aria-label="Yoqmadi"
                aria-pressed={eng.my_vote === 'dislike'}
                disabled={busy}
                onClick={() => onClick('dislike')}
            >
                <ThumbDown filled={eng.my_vote === 'dislike'} />
                {eng.dislikes}
            </button>
            <LoginModal
                open={loginOpen}
                title="Baholash uchun kiring"
                onClose={() => {
                    setLoginOpen(false)
                    setPending(null)
                }}
                onSuccess={() => {
                    if (pending) void applyVote(pending)
                    setPending(null)
                }}
            />
        </>
    )
}
