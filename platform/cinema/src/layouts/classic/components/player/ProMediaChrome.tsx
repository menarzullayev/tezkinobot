/**
 * Branded media-chrome shell around a progressive/HLS <video>.
 * Keeps our hls.js attach path; replaces native `controls` with a Tezkino chrome.
 */
import { forwardRef, type ReactNode, type Ref, type SyntheticEvent, type VideoHTMLAttributes } from 'react'
import {
    MediaControlBar,
    MediaController,
    MediaFullscreenButton,
    MediaLoadingIndicator,
    MediaMuteButton,
    MediaPipButton,
    MediaPlayButton,
    MediaSeekBackwardButton,
    MediaSeekForwardButton,
    MediaTimeDisplay,
    MediaTimeRange,
    MediaVolumeRange,
} from 'media-chrome/react'

export type ProMediaChromeProps = {
    videoRef: Ref<HTMLVideoElement>
    videoProps: VideoHTMLAttributes<HTMLVideoElement> & {
        onLoadedMetadata?: (e: SyntheticEvent<HTMLVideoElement>) => void
        onTimeUpdate?: (e: SyntheticEvent<HTMLVideoElement>) => void
        onPause?: (e: SyntheticEvent<HTMLVideoElement>) => void
        onEnded?: (e: SyntheticEvent<HTMLVideoElement>) => void
        onError?: (e: SyntheticEvent<HTMLVideoElement>) => void
        onWaiting?: (e: SyntheticEvent<HTMLVideoElement>) => void
        onPlaying?: (e: SyntheticEvent<HTMLVideoElement>) => void
        onCanPlay?: (e: SyntheticEvent<HTMLVideoElement>) => void
    }
    /** Top overlay (title / preview badge / close). */
    topBar?: ReactNode
    /** Extra controls in the bar (e.g. quality menu). */
    trailingControls?: ReactNode
    /** Overlays above the video (errors, resume, blocked). */
    overlays?: ReactNode
    className?: string
}

const ProMediaChrome = forwardRef<HTMLElement, ProMediaChromeProps>(function ProMediaChrome(
    { videoRef, videoProps, topBar, trailingControls, overlays, className },
    _ref,
) {
    return (
        <MediaController className={`pro-chrome${className ? ` ${className}` : ''}`} autohide="2.4">
            <video
                ref={videoRef}
                slot="media"
                className="pro-chrome__video"
                playsInline
                autoPlay
                {...videoProps}
            >
                Brauzeringiz videoni qo‘llab-quvvatlamaydi.
            </video>

            <MediaLoadingIndicator slot="centered-chrome" className="pro-chrome__loading" />

            {topBar && (
                <div slot="top-chrome" className="pro-chrome__top">
                    {topBar}
                </div>
            )}

            {overlays}

            <MediaControlBar className="pro-chrome__bar">
                <MediaPlayButton className="pro-chrome__btn" />
                <MediaSeekBackwardButton seekOffset={10} className="pro-chrome__btn" />
                <MediaSeekForwardButton seekOffset={10} className="pro-chrome__btn" />
                <MediaTimeRange className="pro-chrome__range" />
                <MediaTimeDisplay showDuration className="pro-chrome__time" />
                <MediaMuteButton className="pro-chrome__btn" />
                <MediaVolumeRange className="pro-chrome__vol" />
                {trailingControls}
                <MediaPipButton className="pro-chrome__btn pro-chrome__btn--desktop" />
                <MediaFullscreenButton className="pro-chrome__btn" />
            </MediaControlBar>
        </MediaController>
    )
})

export default ProMediaChrome
