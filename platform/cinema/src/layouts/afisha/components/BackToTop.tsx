import { useEffect, useState } from 'react'

/**
 * Uzun katalog sahifasida yuqoriga qaytish. Ekran balandligining ikki barobaridan
 * pastga tushilgandagina paydo bo'ladi — aks holda u har doim yo'lda turadi.
 */
export default function BackToTop() {
    const [visible, setVisible] = useState(false)

    useEffect(() => {
        const onScroll = () => setVisible(window.scrollY > window.innerHeight * 2)
        onScroll()
        window.addEventListener('scroll', onScroll, { passive: true })
        return () => window.removeEventListener('scroll', onScroll)
    }, [])

    if (!visible) return null

    const toTop = () => {
        const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
        window.scrollTo({ top: 0, behavior: reduced ? 'auto' : 'smooth' })
    }

    return (
        <button
            type="button"
            className="to-top glass glass--thick glass--accent glass--bevel glass--interactive"
            data-glass
            onClick={toTop}
            aria-label="Yuqoriga qaytish"
        >
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M12 19V5M5 12l7-7 7 7" />
            </svg>
        </button>
    )
}
