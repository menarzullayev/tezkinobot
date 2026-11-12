import type { CatalogMediaFile } from '../../../lib/api'
import { formatFileSize } from '../../../lib/format'
import { qualityBadge } from '../lib/tone'
import { SectionHead } from './DetailView'

interface DownloadListProps {
    files: CatalogMediaFile[]
    /** Public code the bot resolves on `?start=`. */
    startCode: string | number
}

// Bot username for the download deep-link. Configurable per deploy, safe fallback otherwise.
const BOT_USERNAME = (import.meta.env.VITE_BOT_USERNAME as string | undefined) ?? 'tezkinotopbot'

const ArrowIcon = () => (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M12 4v11m0 0 4-4m-4 4-4-4M5 20h14" />
    </svg>
)

/**
 * "Yuklab olish" — each media file hands off to the Telegram bot deep-link
 * (https://t.me/<bot>?start=<code>), where the file is actually delivered.
 * There is no public direct-download URL, so this is a hand-off, not a download.
 */
export default function DownloadList({ files, startCode }: DownloadListProps) {
    if (files.length === 0) return null
    const deepLink = `https://t.me/${BOT_USERNAME}?start=${encodeURIComponent(String(startCode))}`

    return (
        <section className="sec">
            <SectionHead title="Yuklab olish" />
            <div className="rows">
                {files.map((file, i) => {
                    const quality = qualityBadge(file.file_type)
                    const size = formatFileSize(file.file_size)
                    return (
                        <a key={file.id} className="row" href={deepLink} target="_blank" rel="noopener noreferrer">
                            <span className="row__n">{String(i + 1).padStart(2, '0')}</span>
                            <span className="row__body">
                                <span className="row__title">
                                    {file.file_name || file.file_type.toUpperCase()}
                                </span>
                                <span className="row__sub">Telegram bot orqali</span>
                            </span>
                            <span className="row__right">
                                {quality && <span className="tag">{quality}</span>}
                                {size && <span>{size}</span>}
                                <ArrowIcon />
                            </span>
                        </a>
                    )
                })}
            </div>
        </section>
    )
}
