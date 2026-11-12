import { useEffect } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import WatchPlayer from '../components/WatchPlayer'
import { StateView } from '../components/StateViews'
import { useCatalogItem, isNotFound } from '../../../lib/api'
import { recordProgress } from '../../../lib/resume'
import { toneForSeed } from '../../../lib/tone'
import { showBackButton } from '../../../lib/telegram'

/** `/watch/:id` — full-bleed immersive watch session (pro chrome). */
export default function WatchPage() {
    const { id } = useParams<{ id: string }>()
    const contentId = Number(id)
    const navigate = useNavigate()
    const { data, isPending, isError, error } = useCatalogItem(contentId)

    const goBack = () => {
        if (Number.isFinite(contentId) && contentId > 0) navigate(`/title/${contentId}`)
        else if (window.history.length > 1) navigate(-1)
        else navigate('/')
    }

    useEffect(() => showBackButton(goBack), [contentId]) // eslint-disable-line react-hooks/exhaustive-deps

    if (isPending) {
        return (
            <div className="watch-stage watch-stage--boot" data-glass-context="media">
                <div className="watch-stage__spinner" aria-hidden="true" />
                <p className="watch-stage__boot-note">Player tayyorlanmoqda…</p>
            </div>
        )
    }

    if (isError || !data) {
        const notFound = isNotFound(error)
        return (
            <div className="watch-stage watch-stage--boot" data-glass-context="media">
                <StateView
                    emoji={notFound ? '🔍' : '😕'}
                    title={notFound ? 'Kontent topilmadi' : 'Yuklashda xatolik'}
                    message={
                        notFound
                            ? "Bunday film yoki kod mavjud emas."
                            : "Ma'lumotni yuklab bo'lmadi. Birozdan so'ng qayta urinib ko'ring."
                    }
                    action={
                        <Link to="/" className="btn btn--ghost">
                            Bosh sahifa
                        </Link>
                    }
                />
            </div>
        )
    }

    return (
        <div className="watch-stage" data-glass-context="media">
            <WatchPlayer
                layout="immersive"
                title={data.title}
                titleId={data.id}
                watchId={data.watch_id ?? null}
                isWatchable={Boolean(data.is_watchable)}
                tone={toneForSeed(data.id)}
                posterUrl={data.poster_url ?? null}
                availableQualities={data.available_qualities}
                forceHls={data.watch_id === 'live-zortv' || data.custom_code === 'live-zortv'}
                autoPlay={Boolean(data.is_watchable && data.watch_id)}
                onClose={goBack}
                onProgress={(pos, dur) => recordProgress(data, pos, dur, Date.now())}
            />
        </div>
    )
}
