import { useCallback, useEffect, useRef, useState } from 'react'
import { useSubmitComplaint } from '../../../lib/api'
import { getTelegramUserId } from '../../../lib/telegram'

interface ReportButtonProps {
    /** Public film code sent as `numeric_id` on the complaint. */
    numericId: number
}

// Matches the backend `reason` column bound (max_length=500); an over-length value is a 422.
const REASON_MAX = 500

/**
 * Subtle copyright / abuse report control for the title detail page.
 *
 * Tapping it opens a small modal with a required `reason` textarea. Submit sends
 * POST /api/complaints { numeric_id, reason, reporter_ref? }; the Telegram user id is
 * attached as `reporter_ref` only when trivially available (otherwise anonymous). The
 * backend returns a constant ack, so success just shows a thank-you and closes.
 */
export default function ReportButton({ numericId }: ReportButtonProps) {
    const [open, setOpen] = useState(false)
    const [reason, setReason] = useState('')
    const [done, setDone] = useState(false)
    const submit = useSubmitComplaint()
    const textareaRef = useRef<HTMLTextAreaElement>(null)

    const close = useCallback(() => {
        setOpen(false)
        setReason('')
        setDone(false)
        submit.reset()
    }, [submit])

    useEffect(() => {
        if (!open) return
        const onKey = (e: KeyboardEvent) => {
            if (e.key === 'Escape') close()
        }
        window.addEventListener('keydown', onKey)
        textareaRef.current?.focus()
        return () => window.removeEventListener('keydown', onKey)
    }, [open, close])

    const trimmed = reason.trim()
    const canSubmit = trimmed.length > 0 && !submit.isPending

    const handleSubmit = (e: React.FormEvent) => {
        e.preventDefault()
        if (!canSubmit) return
        const userId = getTelegramUserId()
        submit.mutate(
            { numeric_id: numericId, reason: trimmed, ...(userId != null ? { reporter_ref: userId } : {}) },
            { onSuccess: () => setDone(true) },
        )
    }

    return (
        <>
            <button type="button" className="report-trigger" onClick={() => setOpen(true)}>
                ⚠️ Shikoyat / mualliflik huquqi
            </button>

            {open && (
                <div className="modal-overlay" onClick={close}>
                    <div
                        className="modal"
                        role="dialog"
                        aria-modal="true"
                        aria-labelledby="report-title"
                        onClick={(e) => e.stopPropagation()}
                    >
                        {done ? (
                            <div>
                                <h2 className="modal__title" id="report-title">
                                    Rahmat
                                </h2>
                                <p className="modal__text">Shikoyatingiz qabul qilindi.</p>
                                <div className="modal__actions">
                                    <button type="button" className="btn btn--primary" onClick={close}>
                                        Yopish
                                    </button>
                                </div>
                            </div>
                        ) : (
                            <form className="report-form" onSubmit={handleSubmit}>
                                <h2 className="modal__title" id="report-title">
                                    Shikoyat yuborish
                                </h2>
                                <p className="modal__text">
                                    Kontent mualliflik huquqini buzsa yoki muammoli bo'lsa, sababini qisqacha yozing.
                                </p>
                                <textarea
                                    ref={textareaRef}
                                    className="report-textarea"
                                    value={reason}
                                    onChange={(e) => setReason(e.target.value.slice(0, REASON_MAX))}
                                    maxLength={REASON_MAX}
                                    rows={4}
                                    placeholder="Sabab (masalan: mualliflik huquqi buzilgan)"
                                    aria-label="Shikoyat sababi"
                                    required
                                />
                                <div className="report-form__foot">
                                    <span className="report-count">
                                        {trimmed.length}/{REASON_MAX}
                                    </span>
                                </div>
                                {submit.isError && (
                                    <p className="report-error" role="alert">
                                        Yuborishda xatolik. Birozdan so'ng qayta urinib ko'ring.
                                    </p>
                                )}
                                <div className="modal__actions">
                                    <button type="button" className="btn btn--ghost" onClick={close}>
                                        Bekor qilish
                                    </button>
                                    <button type="submit" className="btn btn--primary" disabled={!canSubmit}>
                                        {submit.isPending ? 'Yuborilmoqda…' : 'Yuborish'}
                                    </button>
                                </div>
                            </form>
                        )}
                    </div>
                </div>
            )}
        </>
    )
}
