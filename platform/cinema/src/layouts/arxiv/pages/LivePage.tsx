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
 * ZO'R TV live — the ticket-gated WatchPlayer (ADR-013 proxy + hls.js).
 *
 * This is the only screen where `--live` red appears: it marks a genuine live
 * transmission, never a "new" badge or a call to action.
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
            <header className="live__bar">
                <Link to="/" className="live__back">
                    ← Katalog
                </Link>
                <div className="live__name">
                    <h1>ZO'R TV</h1>
                    <span className="live__pill">
                        <span className="live__dot" aria-hidden="true" />
                        JONLI
                    </span>
                </div>
                <time className="live__clock">{now}</time>
            </header>

            <main className="live__stage">
                <WatchPlayer
                    watchId={ZORTV_WATCH_ID}
                    isWatchable
                    forceHls
                    autoPlay
                    availableQualities={ZORTV_QUALITIES}
                />
                <p className="live__note">
                    kanal 1016 · kod <Link to="/code/91016">91016</Link>
                </p>
            </main>
        </div>
    )
}
