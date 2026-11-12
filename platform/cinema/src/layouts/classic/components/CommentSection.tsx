import { useCallback, useEffect, useState, type FormEvent } from 'react'
import type { TitleComment } from '../../../lib/api'
import { deleteComment, fetchComments, postComment, reportComment } from '../../../lib/engagement'
import { hasIdentity } from '../../../lib/identity'
import { hapticImpact } from '../../../lib/telegram'
import LoginModal from './LoginModal'

type Props = {
    contentId: number
    initialCount?: number
}

function formatWhen(iso: string): string {
    try {
        const d = new Date(iso)
        if (Number.isNaN(d.getTime())) return ''
        return d.toLocaleDateString('uz-UZ', { day: 'numeric', month: 'short', year: 'numeric' })
    } catch {
        return ''
    }
}

export default function CommentSection({ contentId, initialCount = 0 }: Props) {
    const [items, setItems] = useState<TitleComment[]>([])
    const [hasMore, setHasMore] = useState(false)
    const [offset, setOffset] = useState(0)
    const [count, setCount] = useState(initialCount)
    const [body, setBody] = useState('')
    const [loading, setLoading] = useState(true)
    const [sending, setSending] = useState(false)
    const [error, setError] = useState<string | null>(null)
    const [loginOpen, setLoginOpen] = useState(false)

    const load = useCallback(
        async (from = 0, append = false) => {
            setLoading(true)
            setError(null)
            try {
                const page = await fetchComments(contentId, { limit: 20, offset: from })
                setItems((prev) => (append ? [...prev, ...page.items] : page.items))
                setHasMore(page.has_more)
                setOffset(from + page.items.length)
                if (!append) setCount((c) => Math.max(c, page.items.length + (page.has_more ? 1 : 0)))
            } catch {
                setError('Fikrlarni yuklab bo‘lmadi.')
            } finally {
                setLoading(false)
            }
        },
        [contentId],
    )

    useEffect(() => {
        void load(0, false)
    }, [load])

    const onSubmit = async (e: FormEvent) => {
        e.preventDefault()
        if (!hasIdentity()) {
            setLoginOpen(true)
            return
        }
        const text = body.trim()
        if (text.length < 2) {
            setError('Fikr juda qisqa.')
            return
        }
        setSending(true)
        setError(null)
        try {
            const created = await postComment(contentId, text)
            setItems((prev) => [created, ...prev])
            setCount((c) => c + 1)
            setBody('')
            hapticImpact('light')
        } catch (err) {
            const status = (err as { response?: { status?: number; data?: { detail?: { error?: string } } } })
                ?.response?.status
            const code = (err as { response?: { data?: { detail?: { error?: string } } }; code?: string })
                ?.response?.data?.detail?.error
            if (status === 401 || (err as { code?: string }).code === 'auth_required') {
                setLoginOpen(true)
            } else if (code === 'blocked') {
                setError('Bu matn qabul qilinmaydi.')
            } else if (code === 'rate_limited' || status === 429) {
                setError('Juda ko‘p urinish. Birozdan so‘ng qayta yozing.')
            } else if (code === 'too_short' || code === 'too_long') {
                setError('Fikr 2–800 belgi bo‘lishi kerak.')
            } else {
                setError('Yuborib bo‘lmadi. Qayta urinib ko‘ring.')
            }
        } finally {
            setSending(false)
        }
    }

    const onDelete = async (id: number) => {
        try {
            await deleteComment(id)
            setItems((prev) => prev.filter((c) => c.id !== id))
            setCount((c) => Math.max(0, c - 1))
        } catch {
            setError('O‘chirib bo‘lmadi.')
        }
    }

    const onReport = async (id: number) => {
        if (!hasIdentity()) {
            setLoginOpen(true)
            return
        }
        try {
            const res = await reportComment(id)
            if (res.hidden) {
                setItems((prev) => prev.filter((c) => c.id !== id))
                setCount((c) => Math.max(0, c - 1))
            }
            hapticImpact('light')
        } catch {
            setError('Shikoyat yuborilmadi.')
        }
    }

    return (
        <section className="tcomments">
            <div className="tsection__head">
                <h2 className="tsection__title">Fikrlar{count > 0 ? ` (${count})` : ''}</h2>
            </div>

            <form className="tcomments__form" onSubmit={onSubmit}>
                <textarea
                    className="tcomments__input"
                    value={body}
                    onChange={(e) => setBody(e.target.value)}
                    maxLength={800}
                    rows={3}
                    placeholder={hasIdentity() ? 'Fikringizni yozing…' : 'Yozish uchun Telegram orqali kiring…'}
                    onFocus={() => {
                        if (!hasIdentity()) setLoginOpen(true)
                    }}
                />
                <div className="tcomments__form-row">
                    <span className="tcomments__hint">{body.trim().length}/800</span>
                    <button type="submit" className="tcta tcta--primary tcomments__send" disabled={sending}>
                        {sending ? 'Yuborilmoqda…' : 'Yuborish'}
                    </button>
                </div>
            </form>

            {error && (
                <p className="tcomments__error" role="alert">
                    {error}
                </p>
            )}

            <ul className="tcomments__list">
                {items.map((c) => (
                    <li key={c.id} className="tcomments__item">
                        <div className="tcomments__meta">
                            <strong>{c.author_name}</strong>
                            <span>{formatWhen(c.created_at)}</span>
                        </div>
                        <p className="tcomments__body">{c.body}</p>
                        <div className="tcomments__actions">
                            {c.is_mine ? (
                                <button type="button" className="tcomments__link" onClick={() => void onDelete(c.id)}>
                                    O‘chirish
                                </button>
                            ) : (
                                <button type="button" className="tcomments__link" onClick={() => void onReport(c.id)}>
                                    Shikoyat
                                </button>
                            )}
                        </div>
                    </li>
                ))}
            </ul>

            {loading && items.length === 0 && <p className="tcomments__empty">Yuklanmoqda…</p>}
            {!loading && items.length === 0 && <p className="tcomments__empty">Hali fikr yo‘q. Birinchi bo‘ling.</p>}

            {hasMore && (
                <button
                    type="button"
                    className="btn btn--ghost tcomments__more"
                    disabled={loading}
                    onClick={() => void load(offset, true)}
                >
                    Yana yuklash
                </button>
            )}

            <LoginModal
                open={loginOpen}
                title="Fikr uchun kiring"
                onClose={() => setLoginOpen(false)}
                onSuccess={() => void load(0, false)}
            />
        </section>
    )
}
