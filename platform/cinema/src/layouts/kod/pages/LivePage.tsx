import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import WatchPlayer from '../components/WatchPlayer'
import { showBackButton } from '../../../lib/telegram'
import { groupCode } from '../lib/code'

/** Fixed bridge ids from scripts/seed_zortv_live.py */
export const ZORTV_WATCH_ID = 'live-zortv'
export const ZORTV_QUALITIES = ['1080p', '720p', '576p']
/** The public code the bot and the command bar both resolve for this channel. */
const ZORTV_CODE = 91016

function clockLabel(d: Date): string {
    return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

/**
 * ZO'R TV — the one screening that is already running.
 *
 * Same ticket-gated WatchPlayer as every other title (ADR-013 proxy + hls.js); only the framing
 * differs, because a live channel has a clock and no start button of its own. Red is reserved for
 * exactly this surface.
 */
export default function LivePage() {
    const [now, setNow] = useState(() => clockLabel(new Date()))

    useEffect(() => {
        const t = window.setInterval(() => setNow(clockLabel(new Date())), 15_000)
        return () => window.clearInterval(t)
    }, [])

    useEffect(
        () =>
            showBackButton(() => {
                if (window.history.length > 1) window.history.back()
                else window.location.href = '/'
            }),
        [],
    )

    return (
        <div className="screen">
            <header className="fascia fascia--screen">
                <div className="fascia__inner">
                    <Link to="/" className="fascia__back">
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                            <path d="M15 5l-7 7 7 7" />
                        </svg>
                        Orqaga
                    </Link>
                    <span className="fascia__brand">
                        <span className="fascia__mark">ZO‘R TV</span>
                    </span>
                    <span className="stamp">
                        <span className="stamp__k">Kod</span>
                        <span className="stamp__v">{groupCode(ZORTV_CODE)}</span>
                    </span>
                </div>
            </header>

            <div className="screen__body">
                <section className="sect">
                    <div className="sect__head">
                        <h1 className="sect__title">Jonli efir</h1>
                        <span className="sect__note">
                            <span className="livepill">
                                <span className="livedot" aria-hidden="true" />
                                Efirda
                            </span>
                            <time className="clock">{now}</time>
                        </span>
                    </div>

                    <WatchPlayer
                        watchId={ZORTV_WATCH_ID}
                        isWatchable
                        forceHls
                        autoPlay
                        availableQualities={ZORTV_QUALITIES}
                    />

                    <p className="sect__foot">
                        Tezkino bileti → Cinerama HLS · kanal 1016 · kod{' '}
                        <Link to={`/code/${ZORTV_CODE}`}>{groupCode(ZORTV_CODE)}</Link>
                    </p>
                </section>
            </div>
        </div>
    )
}
