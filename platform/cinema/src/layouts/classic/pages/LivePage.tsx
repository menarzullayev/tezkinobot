import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import WatchPlayer from '../components/WatchPlayer'
import { showBackButton } from '../../../lib/telegram'

/** Fixed bridge ids from scripts/seed_zortv_live.py */
export const ZORTV_WATCH_ID = 'live-zortv'
export const ZORTV_QUALITIES = ['1080p', '720p', '576p']

function clockLabel(d: Date): string {
    const hh = String(d.getHours()).padStart(2, '0')
    const mm = String(d.getMinutes()).padStart(2, '0')
    return `${hh}:${mm}`
}

/**
 * Immersive ZO'R TV live surface — ticket-gated WatchPlayer (ADR-013 proxy + hls.js).
 * Outside the parchment Layout shell (same pattern as TitlePage).
 */
export default function LivePage() {
    const [now, setNow] = useState(() => clockLabel(new Date()))

    useEffect(() => {
        const t = window.setInterval(() => setNow(clockLabel(new Date())), 15_000)
        return () => window.clearInterval(t)
    }, [])

    useEffect(() => showBackButton(() => {
        window.history.length > 1 ? window.history.back() : (window.location.href = '/')
    }), [])

    return (
        <div className="live">
            <div className="live__room" aria-hidden="true" />
            <header className="live__top">
                <Link to="/" className="live__back">
                    ← Orqaga
                </Link>
                <div className="live__brand">
                    <span className="live__mark">ZO'R</span>
                    <span className="live__tv">TV</span>
                </div>
                <div className="live__meta">
                    <span className="live__pill">
                        <span className="live__dot" />
                        LIVE
                    </span>
                    <time className="live__clock">{now}</time>
                </div>
            </header>

            <main className="live__stage">
                <div className="live__tv">
                    <div className="live__bezel">
                        <WatchPlayer
                            watchId={ZORTV_WATCH_ID}
                            isWatchable
                            forceHls
                            autoPlay
                            availableQualities={ZORTV_QUALITIES}
                            tone="#0a0b0e"
                        />
                    </div>
                    <div className="live__stand" aria-hidden="true" />
                </div>
                <p className="live__hint">
                    Tezkino ticket → Cinerama HLS · kanal 1016 · kod{' '}
                    <Link to="/code/91016">91016</Link>
                </p>
            </main>
        </div>
    )
}
